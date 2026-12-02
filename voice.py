import os
import re
import sys
import time
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel
import tts

SR = 16000
ASR_MODEL = os.environ.get("VH_ASR_MODEL", "small")
ALLOWED_LANGS = ("en", "ja")
_model = None
LAST_TRANSCRIBE_SECONDS = 0.0

VK_CODES = {
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "RCONTROL": 0xA3,
}

HINTS = {
    "en": (
        "Desktop voice commands: click, button, icon, menu, window, type, "
        "press, hotkey, scroll, open, close, confirm, yes, no, cancel."
    ),
    "ja": (
        "パソコン音声操作コマンド。クリック、ボタン、アイコン、入力、押す、"
        "スクロール、開く、閉じる、確認、はい、いいえ、キャンセル。"
    ),
    "ne": (
        "कम्प्युटर आवाज आदेश: क्लिक, बटन, आइकन, मेनु, टाइप, थिच्नुहोस्, "
        "खोल्नुहोस्, बन्द, पुष्टि, हो, होइन, रद्द।"
    ),
}

YES_WORDS = {
    "yes", "yeah", "yep", "confirm", "proceed", "ok", "okay", "approve", "do it",
    "はい", "うん", "実行", "いいよ", "オッケー", "オーケー", "お願い",
    "हो", "हुन्छ", "ठिक छ", "गर्नुहोस्",
}

NO_WORDS_EN = {
    "no", "nope", "nah", "not", "don't", "dont", "cannot", "can't", "cant",
    "cancel", "stop", "abort", "never", "wait", "deny", "reject", "negative",
}

NO_WORDS_JA = (
    "いいえ", "いや", "ううん", "だめ", "ダメ", "やめ", "キャンセル",
    "中止", "しないで", "しない", "ちがう", "違う", "結構", "いらない", "不要",
)

NO_WORDS_NE = (
    "होइन", "हुँदैन", "रद्द", "रोक", "नगर्नुहोस्", "नाइँ", "चाहिँदैन",
)


def get_allowed_langs(langs=None):
    raw = langs or os.environ.get("VH_LANGS")
    if not raw:
        return ALLOWED_LANGS
    if isinstance(raw, (list, tuple)):
        parsed = tuple(str(x).strip().lower() for x in raw if str(x).strip())
    else:
        parsed = tuple(x.strip().lower() for x in str(raw).split(",") if x.strip())
    return parsed or ALLOWED_LANGS


def get_model():
    global _model
    if _model is None:
        _model = WhisperModel(ASR_MODEL, device="cpu", compute_type="int8")
    return _model


def detect_en_ja(model, audio, allowed_langs=None):
    allowed = get_allowed_langs(allowed_langs)
    _, _, probs = model.detect_language(audio)
    candidates = [(code, p) for code, p in probs if code in allowed]
    if not candidates:
        return allowed[0]
    return max(candidates, key=lambda x: x[1])[0]


def _transcribe_frames(frames, allowed_langs=None):
    global LAST_TRANSCRIBE_SECONDS
    if not frames:
        LAST_TRANSCRIBE_SECONDS = 0.0
        return "", "en"

    audio = np.concatenate(frames).flatten()
    if audio.size == 0 or float(np.max(np.abs(audio))) < 1e-4:
        LAST_TRANSCRIBE_SECONDS = 0.0
        print("[silent] (no speech detected)")
        return "", "en"

    model = get_model()
    t0 = time.time()
    lang = detect_en_ja(model, audio, allowed_langs=allowed_langs)
    segments, _ = model.transcribe(
        audio, language=lang, vad_filter=True,
        beam_size=5, initial_prompt=HINTS.get(lang, HINTS["en"]),
    )
    text = "".join(s.text for s in segments).strip()
    LAST_TRANSCRIBE_SECONDS = time.time() - t0
    print(f"[{lang}] {text}")
    return text, lang


def listen_with_lang(start_prompt="Press Enter to START speaking...", allowed_langs=None):
    input(start_prompt)
    frames = []

    def callback(indata, n, t, status):
        frames.append(indata.copy())

    try:
        with sd.InputStream(samplerate=SR, channels=1, dtype="float32", callback=callback):
            input("Speaking... press Enter to STOP")
    except sd.PortAudioError as e:
        raise RuntimeError(f"Microphone error: {e}. Check your audio input device.") from e

    return _transcribe_frames(frames, allowed_langs=allowed_langs)


def _is_vk_down(vk):
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def listen_ptt_with_lang(key_name=None, allowed_langs=None, status_fn=None):
    """Global Push-to-Talk listener: hold key_name (default F8) to record without leaving the active window."""
    key_label = (key_name or os.environ.get("VH_PTT_KEY", "F8")).upper()
    vk = VK_CODES.get(key_label, VK_CODES["F8"])
    if sys.platform != "win32":
        return listen_with_lang(allowed_langs=allowed_langs)

    print(f"Hold [{key_label}] to speak (Ctrl+C to quit)...")
    if status_fn:
        status_fn("idle", f"Hold {key_label} to speak")
    while not _is_vk_down(vk):
        time.sleep(0.03)

    frames = []

    def callback(indata, n, t, status):
        frames.append(indata.copy())

    print(f"Recording (release [{key_label}] when done)...")
    if status_fn:
        status_fn("listening", f"Recording ({key_label} held)...")
    try:
        with sd.InputStream(samplerate=SR, channels=1, dtype="float32", callback=callback):
            while _is_vk_down(vk):
                time.sleep(0.03)
    except sd.PortAudioError as e:
        raise RuntimeError(f"Microphone error: {e}. Check your audio input device.") from e

    return _transcribe_frames(frames, allowed_langs=allowed_langs)


def listen():
    text, _ = listen_with_lang()
    return text


def is_affirmative(text):
    clean = re.sub(r"[.!?,。、！？।॥\s]+", " ", (text or "").lower()).strip()
    if not clean:
        return False

    tokens = set(clean.split())
    tokens_no_apos = set(re.sub(r"['’]", "", clean).split())

    if tokens & NO_WORDS_EN or tokens_no_apos & NO_WORDS_EN:
        return False
    if any(neg in clean for neg in NO_WORDS_JA):
        return False
    if any(neg in clean for neg in NO_WORDS_NE):
        return False

    if clean in YES_WORDS:
        return True

    for w in YES_WORDS:
        if w.isascii():
            if re.search(rf"\b{re.escape(w)}\b", clean):
                return True
        elif w in ("うん", "हो"):
            if w in tokens:
                return True
        elif w in clean:
            return True
    return False


def confirm_voice(action, ptt=False, ptt_key=None, tts_enabled=None, allowed_langs=None, status_fn=None):
    print(f"\n[SAFETY GATE] Risky action: {action}")
    tts.speak("Risky action. Say yes to confirm, or no to cancel.", lang="en", enabled=tts_enabled)
    if ptt:
        text, lang = listen_ptt_with_lang(key_name=ptt_key, allowed_langs=allowed_langs, status_fn=status_fn)
    else:
        text, lang = listen_with_lang(
            "Say YES / はい / हो to confirm, or NO / いいえ / होइन to cancel (press Enter to start)...",
            allowed_langs=allowed_langs,
        )
    approved = is_affirmative(text)
    verdict = "APPROVED" if approved else "CANCELLED"
    print(f"[SAFETY GATE] Heard '{text}' ({lang}) -> {verdict}")
    tts.speak("Approved." if approved else "Cancelled.", lang="en", enabled=tts_enabled)
    return approved


if __name__ == "__main__":
    listen()