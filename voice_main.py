import argparse
import json
import os
import re
import sys
import pyautogui
from hud import StatusHUD
import tts
from voice import listen_with_lang, listen_ptt_with_lang, confirm_voice
from main import run

DEFAULT_TARGET = ".*- Notepad"
EXIT_COMMANDS = {"quit", "exit", "stop", "終了", "終わり", "やめる", "बन्द", "बाहिर"}


def _is_exit_command(text):
    clean = re.sub(r"[.!?,。、！？।॥\s]+", " ", (text or "").lower()).strip()
    return clean in EXIT_COMMANDS


def run_once(target, max_steps=8, ptt=False, ptt_key="F8", tts_enabled=None, langs=None, status_fn=None):
    if ptt:
        text, lang = listen_ptt_with_lang(key_name=ptt_key, allowed_langs=langs, status_fn=status_fn)
    else:
        if status_fn:
            status_fn("listening", "Press Enter in terminal to speak")
        text, lang = listen_with_lang(allowed_langs=langs)

    os.makedirs("logs", exist_ok=True)
    with open("logs/asr.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"lang": lang, "heard": text, "target": target}, ensure_ascii=False) + "\n")
    if not text:
        print("Nothing heard.")
        if status_fn:
            status_fn("idle", "Nothing heard")
        return True
    if _is_exit_command(text):
        print("Exit command heard.")
        tts.speak("Goodbye.", lang="en", enabled=tts_enabled)
        return False

    def gate_fn(action):
        return confirm_voice(
            action, ptt=ptt, ptt_key=ptt_key, tts_enabled=tts_enabled,
            allowed_langs=langs, status_fn=status_fn,
        )

    ok = run(text, target, max_steps=max_steps, confirm_fn=gate_fn, status_fn=status_fn)
    if ok:
        tts.speak("はい、完了しました。" if lang == "ja" else "Done.", lang=lang, enabled=tts_enabled)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VoiceHands voice-controlled Windows agent")
    parser.add_argument("target", nargs="?", default=DEFAULT_TARGET,
                        help=f"Target window title regex (default: {DEFAULT_TARGET!r})")
    parser.add_argument("--loop", action="store_true",
                        help="Keep listening for commands until Ctrl+C or 'quit'/'exit'/'終了'")
    parser.add_argument("--ptt", action="store_true",
                        help="Hands-free Push-to-Talk mode (hold hotkey inside any window)")
    parser.add_argument("--ptt-key", default=os.environ.get("VH_PTT_KEY", "F8"),
                        help="Push-to-Talk hotkey: F8, F9, F10, or RCONTROL (default: F8)")
    parser.add_argument("--hud", action="store_true",
                        help="Show always-on-top click-through floating status pill")
    parser.add_argument("--tts", action="store_true",
                        help="Speak safety prompts and completion status via local Windows SAPI5")
    parser.add_argument("--langs", default=os.environ.get("VH_LANGS", "en,ja"),
                        help="Comma-separated allowed Whisper language codes (e.g. 'en,ja' or 'en,ja,ne')")
    parser.add_argument("--max-steps", type=int, default=8,
                        help="Maximum planner steps per voice command (default: 8)")
    args = parser.parse_args()

    hud_overlay = StatusHUD(enabled=args.hud or None)
    tts_flag = True if args.tts else None
    print(f"VoiceHands ready (target window: {args.target} | langs: {args.langs})")
    try:
        while True:
            keep_going = run_once(
                args.target,
                max_steps=args.max_steps,
                ptt=args.ptt,
                ptt_key=args.ptt_key,
                tts_enabled=tts_flag,
                langs=args.langs,
                status_fn=hud_overlay.set_status,
            )
            if not args.loop or not keep_going:
                break
    except (pyautogui.FailSafeException, KeyboardInterrupt):
        print("\nVoiceHands stopped.")
        hud_overlay.close()
        sys.exit(0)
    except Exception as e:
        print(f"VoiceHands stopped with error: {e}")
        hud_overlay.close()
        sys.exit(1)
    hud_overlay.close()