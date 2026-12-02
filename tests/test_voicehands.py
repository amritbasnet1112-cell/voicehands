import builtins
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(ROOT, "benchmark")


def _flatten_vals(seq):
    out = []
    for item in seq:
        if isinstance(item, (list, tuple)):
            out.extend(_flatten_vals(item))
        else:
            out.append(item)
    return out


class _FakeAudio(list):
    @property
    def size(self):
        return len(self)


def _install_stubs():
    """Install lightweight stubs for optional/hardware-bound dependencies."""
    np_mod = types.ModuleType("numpy")
    np_mod.concatenate = lambda frames: types.SimpleNamespace(
        flatten=lambda: _FakeAudio(_flatten_vals(frames))
    )
    np_mod.max = lambda arr: max(arr) if len(arr) else 0.0
    np_mod.abs = lambda arr: [abs(x) for x in arr]
    sys.modules["numpy"] = np_mod

    sd_mod = types.ModuleType("sounddevice")

    class PortAudioError(Exception):
        pass

    sd_mod.PortAudioError = PortAudioError
    sd_mod.InputStream = MagicMock()
    sys.modules["sounddevice"] = sd_mod

    fw_mod = types.ModuleType("faster_whisper")
    fw_mod.WhisperModel = MagicMock()
    sys.modules["faster_whisper"] = fw_mod

    pg_mod = types.ModuleType("pyautogui")

    class FailSafeException(Exception):
        pass

    pg_mod.FailSafeException = FailSafeException
    pg_mod.FAILSAFE = True
    pg_mod.PAUSE = 0.3
    pg_mod.size = MagicMock(return_value=(1920, 1080))
    pg_mod.click = MagicMock()
    pg_mod.hotkey = MagicMock()
    pg_mod.press = MagicMock()
    pg_mod.scroll = MagicMock()
    sys.modules["pyautogui"] = pg_mod

    clip_state = {"val": "ORIGINAL_CLIP"}
    clip_mod = types.ModuleType("pyperclip")

    def copy(v):
        clip_state["val"] = v

    def paste():
        return clip_state["val"]

    clip_mod.copy = MagicMock(side_effect=copy)
    clip_mod.paste = MagicMock(side_effect=paste)
    sys.modules["pyperclip"] = clip_mod

    ol_mod = types.ModuleType("ollama")
    ol_mod.chat = MagicMock()
    sys.modules["ollama"] = ol_mod

    pil_mod = types.ModuleType("PIL")
    img_mod = types.ModuleType("PIL.Image")
    img_mod.LANCZOS = 1
    draw_mod = types.ModuleType("PIL.ImageDraw")
    draw_mod.Draw = MagicMock()
    grab_mod = types.ModuleType("PIL.ImageGrab")
    grab_mod.grab = MagicMock()
    pil_mod.Image = img_mod
    pil_mod.ImageDraw = draw_mod
    pil_mod.ImageGrab = grab_mod
    sys.modules["PIL"] = pil_mod
    sys.modules["PIL.Image"] = img_mod
    sys.modules["PIL.ImageDraw"] = draw_mod
    sys.modules["PIL.ImageGrab"] = grab_mod

    pwa_mod = types.ModuleType("pywinauto")
    pwa_mod.Desktop = MagicMock()
    sys.modules["pywinauto"] = pwa_mod


_install_stubs()
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if BENCH not in sys.path:
    sys.path.insert(0, BENCH)

import tts  # noqa: E402
import hud  # noqa: E402
import som  # noqa: E402
import voice  # noqa: E402
import act as act_mod  # noqa: E402
import planner  # noqa: E402
import observe as observe_mod  # noqa: E402
import ground  # noqa: E402
import main as main_mod  # noqa: E402
import make_readme  # noqa: E402
import voice_main  # noqa: E402


class _FakeRect:
    def __init__(self, left, top, right, bottom):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom


class _FakeElement:
    def __init__(self, name, control_type, rect, visible=True):
        self.element_info = types.SimpleNamespace(name=name, control_type=control_type)
        self._rect = rect
        self._visible = visible

    def is_visible(self):
        return self._visible

    def rectangle(self):
        return self._rect


class _FakeWindow:
    def __init__(self, title, rect, descendants=None, minimized=False):
        self._title = title
        self._rect = rect
        self._descendants = descendants or []
        self._minimized = minimized
        self.restored = False
        self.focused = False

    def window_text(self):
        return self._title

    def rectangle(self):
        return self._rect

    def descendants(self):
        return self._descendants

    def is_minimized(self):
        return self._minimized

    def restore(self):
        self.restored = True
        self._minimized = False

    def set_focus(self):
        self.focused = True


class _FakeGridImage:
    """Synthetic RGB image supporting resize(), getdata(), and save() for SoM tests."""

    def __init__(self, w, h, rect_patch=None):
        self.size = (w, h)
        self._rect_patch = rect_patch  # (x0, y0, x1, y1, color)

    def resize(self, sz, *args):
        w, h = sz
        patch = None
        if self._rect_patch:
            px0, py0, px1, py1, col = self._rect_patch
            sx, sy = w / self.size[0], h / self.size[1]
            patch = (int(px0 * sx), int(py0 * sy), int(px1 * sx), int(py1 * sy), col)
        return _FakeGridImage(w, h, patch)

    def getdata(self):
        w, h = self.size
        out = []
        p = self._rect_patch
        for y in range(h):
            for x in range(w):
                if p and p[0] <= x < p[2] and p[1] <= y < p[3]:
                    out.append(p[4])
                else:
                    out.append((250, 250, 250))
        return out

    def save(self, buf, format="PNG"):
        buf.write(b"FAKEPNG")


class TestVoiceAndTrilingual(unittest.TestCase):
    def test_is_affirmative_en_ja_ne(self):
        positives = (
            "yes", "Yes!", "yeah", "yep", "confirm", "proceed", "ok", "okay",
            "approve", "do it", "please do it",
            "はい", "はい。", "うん", "実行", "いいよ", "オッケー", "オーケー", "お願い",
            "हो", "हो।", "हुन्छ", "ठिक छ", "सुरु गर्नुहोस्",
        )
        for s in positives:
            with self.subTest(pos=s):
                self.assertTrue(voice.is_affirmative(s))

        negatives = (
            "", "   ", "...", "maybe",
            "no", "no, don't do it", "do not proceed", "cancel", "stop", "abort", "nope", "never",
            "いいえ", "ううん", "キャンセル", "キャンセルお願いします", "実行しないで",
            "はい、いいえ", "だめ", "ダメ", "やめて", "違う", "うん、だめ",
            "結構です", "いらない", "不要",
            "होइन", "होइन, नगर्नुहोस्", "हुँदैन", "रद्द गर्नुहोस्", "रोक", "नाइँ",
        )
        for s in negatives:
            with self.subTest(neg=s):
                self.assertFalse(voice.is_affirmative(s))

    def test_allowed_langs_parsing(self):
        self.assertEqual(voice.get_allowed_langs("en, ja, ne"), ("en", "ja", "ne"))
        self.assertEqual(voice.get_allowed_langs(["en", "ja"]), ("en", "ja"))

    def test_listen_skips_silence_and_tracks_transcribe_seconds(self):
        class SilentStream:
            def __init__(self, samplerate, channels, dtype, callback):
                self.callback = callback

            def __enter__(self):
                self.callback([[0.0, 0.0, 0.0]], 3, None, None)
                return self

            def __exit__(self, *args):
                return False

        voice.LAST_TRANSCRIBE_SECONDS = 99.0
        with patch.object(voice.sd, "InputStream", SilentStream), \
             patch.object(builtins, "input", return_value=""):
            text, lang = voice.listen_with_lang()
        self.assertEqual((text, lang), ("", "en"))
        self.assertEqual(voice.LAST_TRANSCRIBE_SECONDS, 0.0)

        class LoudStream:
            def __init__(self, samplerate, channels, dtype, callback):
                self.callback = callback

            def __enter__(self):
                self.callback([[0.25, -0.25]], 2, None, None)
                return self

            def __exit__(self, *args):
                return False

        fake_model = MagicMock()
        fake_model.detect_language.return_value = ("ne", 0.92, [("ne", 0.92), ("en", 0.05)])
        fake_model.transcribe.return_value = ([types.SimpleNamespace(text="सेभ बटन")], None)
        with patch.object(voice.sd, "InputStream", LoudStream), \
             patch.object(voice, "get_model", return_value=fake_model), \
             patch.object(builtins, "input", return_value=""):
            text, lang = voice.listen_with_lang(allowed_langs=("en", "ja", "ne"))
        self.assertEqual((text, lang), ("सेभ बटन", "ne"))
        self.assertGreaterEqual(voice.LAST_TRANSCRIBE_SECONDS, 0.0)

    def test_listen_portaudio_error_raises_runtime_error(self):
        with patch.object(voice.sd, "InputStream", side_effect=voice.sd.PortAudioError("no mic")), \
             patch.object(builtins, "input", return_value=""):
            with self.assertRaises(RuntimeError):
                voice.listen_with_lang()

    def test_voice_main_exit_commands(self):
        for s in ("quit", "Exit.", "終了", "やめる！", "बन्द", "बाहिर।"):
            self.assertTrue(voice_main._is_exit_command(s))
        self.assertFalse(voice_main._is_exit_command("Click Save"))


class TestHUDAndTTS(unittest.TestCase):
    def test_disabled_hud_and_tts_are_safe_noops(self):
        overlay = hud.StatusHUD(enabled=False)
        overlay.set_status("listening", "Hold F8")
        self.assertEqual(overlay.last_state, ("listening", "Hold F8"))
        overlay.close()

        self.assertFalse(tts.speak("Hello", enabled=False))
        self.assertFalse(tts.speak("", enabled=True))


class TestAct(unittest.TestCase):
    def setUp(self):
        sys.modules["pyautogui"].click.reset_mock()
        sys.modules["pyautogui"].hotkey.reset_mock()
        sys.modules["pyautogui"].press.reset_mock()
        sys.modules["pyautogui"].scroll.reset_mock()
        sys.modules["pyperclip"].copy.reset_mock()
        sys.modules["pyperclip"].paste.reset_mock()
        sys.modules["pyperclip"].copy("ORIGINAL_CLIP")

    def test_click_valid_string_and_missing(self):
        items = [{"id": 12, "box": [10, 20, 30, 40]}]
        act_mod.act({"action": "click", "id": 12}, items)
        sys.modules["pyautogui"].click.assert_called_with(20, 30)

        act_mod.act({"action": "click", "id": "12"}, items)
        self.assertEqual(sys.modules["pyautogui"].click.call_count, 2)

        with self.assertRaises(ValueError):
            act_mod.act({"action": "click", "id": 999}, items)

    def test_type_preserves_clipboard_and_rejects_none(self):
        act_mod.act({"action": "type", "text": "hello"}, [])
        sys.modules["pyautogui"].hotkey.assert_called_with("ctrl", "v")
        self.assertEqual(sys.modules["pyperclip"].paste(), "ORIGINAL_CLIP")

        with self.assertRaises(ValueError):
            act_mod.act({"action": "type", "text": None}, [])

    def test_hotkey_and_press_normalization(self):
        act_mod.act({"action": "hotkey", "keys": ["Control+A"]}, [])
        sys.modules["pyautogui"].hotkey.assert_called_with("ctrl", "a")

        with self.assertRaises(ValueError):
            act_mod.act({"action": "hotkey", "keys": []}, [])

        act_mod.act({"action": "press", "keys": ["Return"]}, [])
        sys.modules["pyautogui"].press.assert_called_with("enter")

        act_mod.act({"action": "press", "keys": ["ctrl+s"]}, [])
        sys.modules["pyautogui"].hotkey.assert_called_with("ctrl", "s")

        with self.assertRaises(ValueError):
            act_mod.act({"action": "press", "keys": []}, [])

    def test_scroll_and_unknown(self):
        act_mod.act({"action": "scroll", "amount": None}, [])
        sys.modules["pyautogui"].scroll.assert_called_with(-500)

        with self.assertRaises(ValueError):
            act_mod.act({"action": "dance"}, [])


class TestPlanner(unittest.TestCase):
    def test_parse_action(self):
        self.assertEqual(planner._parse_action('{"action":"done"}'), {"action": "done"})
        fenced = '```json\n{"action":"click","id":1}\n```'
        self.assertEqual(planner._parse_action(fenced), {"action": "click", "id": 1})
        self.assertEqual(planner._parse_action('[{"action":"done"}]'), {"action": "done"})
        with self.assertRaises(ValueError):
            planner._parse_action("not json")
        with self.assertRaises(ValueError):
            planner._parse_action("[1, 2, 3]")

    def test_compact_history_matches_fewshot_examples(self):
        self.assertEqual(
            planner.format_history_entry({"action": "click", "id": 12, "name": "Save"}),
            'click id 12 "Save"',
        )
        self.assertEqual(
            planner.format_history_entry({"action": "click", "id": 1, "name": "(text area)"}),
            "click id 1",
        )
        self.assertEqual(
            planner.format_history_entry({"action": "type", "text": "hi"}),
            'type "hi"',
        )
        self.assertEqual(
            planner.format_history_entry({"action": "press", "keys": ["end"]}),
            "press end",
        )
        self.assertEqual(
            planner.format_history_entry({"action": "click_desc", "text": "the star icon"}),
            'click_desc "the star icon"',
        )
        self.assertEqual(
            planner.format_history_list([
                {"action": "click", "id": 1, "name": "(text area)"},
                {"action": "type", "text": "hi"},
            ]),
            '[click id 1, type "hi"]',
        )


class TestSetOfMarkAndGround(unittest.TestCase):
    def test_som_visual_region_proposal_and_parsing(self):
        # Unlabeled red square at (100, 200, 220, 320) on a 600x500 page
        img = _FakeGridImage(600, 500, rect_patch=(100, 200, 220, 320, (229, 57, 53)))
        regions = som.propose_regions(None, img, (0, 0, 600, 500), top_frac=0.17)
        self.assertEqual(len(regions), 1)
        x0, y0, x1, y1 = regions[0]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        self.assertTrue(100 <= cx <= 220 and 200 <= cy <= 320)

        self.assertEqual(som.parse_som_answer('{"mark": 1, "label": "red square"}', 3), 1)
        self.assertIsNone(som.parse_som_answer('{"mark": 0}', 3))
        self.assertIsNone(som.parse_som_answer('{"mark": 9}', 3))

    def test_ground_hybrid_som_clicks_selected_mark(self):
        sys.modules["pyautogui"].click.reset_mock()
        win = _FakeWindow("VH Hard Page - Microsoft Edge", _FakeRect(50, 60, 650, 560), descendants=[])

        def desktop_window(**kwargs):
            return win

        sys.modules["pywinauto"].Desktop.return_value.window.side_effect = desktop_window
        fake_shot = _FakeGridImage(600, 500, rect_patch=(100, 200, 220, 320, (229, 57, 53)))
        sys.modules["PIL"].ImageGrab.grab.return_value.convert.return_value = fake_shot
        sys.modules["ollama"].chat.return_value = {
            "message": {"content": '{"mark": 1, "label": "red square"}'}
        }
        try:
            ok, note = ground.click(r"VH Hard Page.*Edge", "the red square", mode="hybrid-som")
            self.assertTrue(ok)
            self.assertTrue(note.startswith("som:#1@("))
            sys.modules["pyautogui"].click.assert_called_once()
        finally:
            sys.modules["pywinauto"].Desktop.return_value.window.side_effect = None

    def test_is_browser_title(self):
        for t in ("VH Mixed Page - Microsoft Edge", "最新情報 - Google Chrome", "Docs - Mozilla Firefox", "Page - Brave"):
            self.assertTrue(observe_mod.is_browser_title(t))
            self.assertTrue(ground._is_browser_title(t))
        self.assertFalse(observe_mod.is_browser_title("Untitled - Notepad"))
        self.assertFalse(ground._is_browser_title("Untitled - Notepad"))

    def test_observe_filters_whitespace_and_zero_area_and_restores_minimized(self):
        win = _FakeWindow(
            "Page - Google Chrome",
            _FakeRect(0, 0, 1000, 1000),
            descendants=[
                _FakeElement("\n", "Text", _FakeRect(10, 300, 100, 350)),
                _FakeElement("Hidden", "Button", _FakeRect(10, 300, 10, 350)),
                _FakeElement("Address", "Edit", _FakeRect(10, 50, 200, 80)),
                _FakeElement("Submit", "Button", _FakeRect(100, 300, 200, 350)),
                _FakeElement("", "Edit", _FakeRect(100, 400, 300, 450)),
            ],
            minimized=True,
        )
        sys.modules["pywinauto"].Desktop.return_value.window.return_value = win
        items = observe_mod.observe(title_re=".*Chrome")
        self.assertTrue(win.restored)
        self.assertEqual([it["name"] for it in items], ["Submit", "(text area)"])

    def test_ground_name_matching_and_equal_length_ambiguity(self):
        self.assertTrue(ground._name_in_desc("保存", "保存ボタンを押して"))
        self.assertTrue(ground._name_in_desc("詳細", "詳細をクリック"))
        self.assertTrue(ground._name_in_desc("OK", "click ok button"))
        self.assertFalse(ground._name_in_desc("end", "click send button"))
        self.assertFalse(ground._name_in_desc("red", "ordered items"))
        self.assertFalse(ground._name_in_desc("X", "click x"))

        win = _FakeWindow(
            "App",
            _FakeRect(0, 0, 1000, 1000),
            descendants=[
                _FakeElement("Open", "Button", _FakeRect(10, 300, 90, 340)),
                _FakeElement("File", "Button", _FakeRect(110, 300, 190, 340)),
            ],
        )
        hit = ground._uia_match(win, "Open File", (0, 0, 1000, 1000), top_frac=0.0)
        self.assertIsNotNone(hit)
        self.assertEqual(hit[3], 2)

    def test_vision_point_parsing_and_error_handling(self):
        fake_img = MagicMock()
        sys.modules["ollama"].chat.return_value = {
            "message": {"content": '```json\n[{"bbox": [10, 20, 30, 60], "label": "btn"}]\n```'}
        }
        x, y, _ = ground._vision_point(fake_img, "the btn")
        self.assertEqual((x, y), (20.0, 40.0))

        zero_win = _FakeWindow("Notepad", _FakeRect(0, 0, 0, 0))
        sys.modules["pywinauto"].Desktop.return_value.window.return_value = zero_win
        ok, note = ground.click("Notepad", "File")
        self.assertFalse(ok)
        self.assertEqual(note, "window:not-visible")

        app_win_no_match = _FakeWindow("Untitled - Notepad", _FakeRect(0, 0, 1000, 1000), descendants=[])
        sys.modules["pywinauto"].Desktop.return_value.window.return_value = app_win_no_match
        sys.modules["PIL"].ImageGrab.grab.return_value.convert.return_value = types.SimpleNamespace(
            size=(1000, 1000), resize=lambda sz, filt: MagicMock()
        )
        with patch.object(ground, "_vision_point", side_effect=ConnectionError("ollama down")):
            ok, note = ground.click(".*Notepad", "missing icon")
        self.assertFalse(ok)
        self.assertIn("vision:error:ollama down", note)


class TestMainRun(unittest.TestCase):
    def test_state_diff_summary(self):
        diff = main_mod.summarize_state_diff(
            "VH Workflow App - Edge",
            "DONE:archived:backup - Edge",
            [{"name": "Archive"}],
            [{"name": "Archive"}, {"name": "Confirm Archive"}],
        )
        self.assertIn("window title changed", diff)
        self.assertIn("'Confirm Archive'", diff)

    def test_action_key_and_risky_guardrails(self):
        k1 = main_mod._action_key({"action": "click", "id": 45, "text": "Alpha button", "keys": []})
        k2 = main_mod._action_key({"action": "click", "id": "45", "text": "", "keys": []})
        self.assertEqual(k1, k2)

        items = [
            {"id": 1, "name": "Submit", "box": [0, 0, 10, 10]},
            {"id": 2, "name": "Delete File", "box": [0, 0, 10, 10]},
            {"id": 3, "name": "削除", "box": [0, 0, 10, 10]},
            {"id": 4, "name": "Save", "box": [0, 0, 10, 10]},
        ]
        self.assertTrue(main_mod._is_risky_action({"action": "click", "id": 1, "risky": False}, items))
        self.assertTrue(main_mod._is_risky_action({"action": "click", "id": 2, "risky": False}, items))
        self.assertTrue(main_mod._is_risky_action({"action": "click", "id": 3, "risky": False}, items))
        self.assertFalse(main_mod._is_risky_action({"action": "click", "id": 4, "risky": False}, items))
        self.assertTrue(main_mod._is_risky_action({"action": "hotkey", "keys": ["Alt", "F4"]}, items))
        self.assertTrue(main_mod._is_risky_action({"action": "hotkey", "keys": ["Shift", "Delete"]}, items))
        self.assertFalse(main_mod._is_risky_action({"action": "press", "keys": ["delete"]}, items))

    def test_run_loop_guard_risky_refocus_and_status_callbacks(self):
        orig_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                active_state = {"title": "Terminal"}
                win = _FakeWindow("Test - Notepad", _FakeRect(0, 0, 800, 600))

                def desktop_window(**kwargs):
                    if kwargs.get("active_only"):
                        return types.SimpleNamespace(window_text=lambda: active_state["title"])
                    return win

                def set_focus_and_activate():
                    win.focused = True
                    active_state["title"] = "Test - Notepad"

                win.set_focus = set_focus_and_activate
                sys.modules["pywinauto"].Desktop.return_value.window.side_effect = desktop_window

                fake_items = [{"id": 1, "name": "Submit", "box": [0, 0, 10, 10]}]
                statuses = []

                def confirm_and_steal_focus(a):
                    active_state["title"] = "Terminal"
                    return True

                with patch.object(main_mod, "observe", return_value=fake_items), \
                     patch.object(main_mod, "act") as mock_act, \
                     patch.object(main_mod, "plan", side_effect=[
                         {"action": "click", "id": 1, "text": "", "keys": [], "risky": False},
                         {"action": "done"},
                     ]):
                    self.assertTrue(main_mod.run(
                        "submit form", r"Test - Notepad",
                        confirm_fn=confirm_and_steal_focus,
                        status_fn=lambda s, d: statuses.append(s),
                    ))
                    mock_act.assert_called_once()
                    self.assertIn("done", statuses)

                with patch.object(main_mod, "observe", return_value=fake_items), \
                     patch.object(main_mod, "plan", return_value={"action": "click", "id": 1, "risky": True}):
                    self.assertFalse(main_mod.run("submit", r"Test - Notepad", confirm_fn=lambda a: False))
            finally:
                sys.modules["pywinauto"].Desktop.return_value.window.side_effect = None
                os.chdir(orig_cwd)


class TestBenchmarksAndReadme(unittest.TestCase):
    def test_actions_since_and_trilingual_metrics(self):
        spec = importlib.util.spec_from_file_location("run_browser", os.path.join(BENCH, "run_browser.py"))
        rb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rb)

        with tempfile.TemporaryDirectory() as tmp:
            rb.RUN_LOG = os.path.join(tmp, "missing.jsonl")
            self.assertEqual(rb.actions_since(0), [])

            log_path = os.path.join(tmp, "run.jsonl")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(json.dumps({"action": {"root": {"id": 0}}}) + "\n")
                f.write(json.dumps({"action": {"action": "hotkey", "keys": ["ctrl", "a"]}}) + "\n")
            rb.RUN_LOG = log_path
            self.assertEqual(rb.actions_since(0), ["None:", "hotkey:ctrl+a"])

        spec_tri = importlib.util.spec_from_file_location(
            "run_asr_trilingual", os.path.join(BENCH, "run_asr_trilingual.py")
        )
        tri = importlib.util.module_from_spec(spec_tri)
        spec_tri.loader.exec_module(tri)
        self.assertEqual(tri.trilingual_error_rate("सेभ बटन क्लिक गर्नुहोस्", "सेभ बटन क्लिक गर्नुहोस्।", "ne"), 0.0)

    def test_make_readme_matches_readme(self):
        log_path = os.path.join(ROOT, "logs", "benchmark.jsonl")
        readme_path = os.path.join(ROOT, "README.md")
        table = make_readme.build_table(log_path)
        with open(readme_path, encoding="utf-8") as f:
            readme = f.read()
        self.assertIn(table, readme)


if __name__ == "__main__":
    unittest.main(verbosity=2)
