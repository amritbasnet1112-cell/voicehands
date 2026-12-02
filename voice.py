import os
import re
import time
import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

SR = 16000
ASR_MODEL = os.environ.get("VH_ASR_MODEL", "small")
ALLOWED_LANGS = ("en", "ja")
_model = None
LAST_TRANSCRIBE_SECONDS = 0.0

HINTS = {
    "en": (
        "Desktop voice commands: click, button, icon, menu, window, type, "
        "press, hotkey, scroll, open, close, confirm, yes, no, cancel."
    ),
    "ja": (
        "パソコン音声操作コマンド。クリック、ボタン、アイコン、入力、押す、"
        "スクロール、開く、閉じる、確認、はい、いいえ、キャンセル。"
    ),
}

YES_WORDS = {
    "yes", "yeah", "yep", "confirm", "proceed", "ok", "okay", "approve", "do it",
    "はい", "うん", "実行", "いいよ", "オッケー", "オーケー", "お願い",
}

NO_WORDS_EN = {
    "no", "nope", "nah", "not", "don't", "dont", "cannot", "can't", "cant",
    "cancel", "stop", "abort", "never", "wait", "deny", "reject", "negative",
}

NO_WORDS_JA = (
    "いいえ", "いや", "ううん", "だめ", "ダメ", "やめ", "キャンセル",
    "中止", "しないで", "しない", "ちがう", "違う", "結構", "いらない", "不要",
)


def get_model():
    global _model
    if _model is None:
        _model = WhisperModel(ASR_MODEL, device="cpu", compute_type="int8")
    return _model


def detect_en_ja(model, audio):
    _, _, probs = model.detect_language(audio)
    candidates = [(code, p) for code, p in probs if code in ALLOWED_LANGS]
    if not candidates:
        return "en"
    return max(candidates, key=lambda x: x[1])[0]


def listen_with_lang(start_prompt="Press Enter to START speaking..."):
    global LAST_TRANSCRIBE_SECONDS
    input(start_prompt)
    frames = []

    def callback(indata, n, t, status):
        frames.append(indata.copy())

    try:
        with sd.InputStream(samplerate=SR, channels=1, dtype="float32", callback=callback):
            input("Speaking... press Enter to STOP")
    except sd.PortAudioError as e:
        raise RuntimeError(f"Microphone error: {e}. Check your audio input device.") from e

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
    lang = detect_en_ja(model, audio)
    segments, _ = model.transcribe(
        audio, language=lang, vad_filter=True,
        beam_size=5, initial_prompt=HINTS[lang],
    )
    text = "".join(s.text for s in segments).strip()
    LAST_TRANSCRIBE_SECONDS = time.time() - t0
    print(f"[{lang}] {text}")
    return text, lang


def listen():
    text, _ = listen_with_lang()
    return text


def is_affirmative(text):
    clean = re.sub(r"[.!?,。、！？\s]+", " ", (text or "").lower()).strip()
    if not clean:
        return False

    tokens = set(clean.split())
    tokens_no_apos = set(re.sub(r"['’]", "", clean).split())

    if tokens & NO_WORDS_EN or tokens_no_apos & NO_WORDS_EN:
        return False
    if any(neg in clean for neg in NO_WORDS_JA):
        return False

    if clean in YES_WORDS:
        return True

    for w in YES_WORDS:
        if w.isascii():
            if re.search(rf"\b{re.escape(w)}\b", clean):
                return True
        elif w == "うん":
            if w in tokens:
                return True
        elif w in clean:
            return True
    return False


def confirm_voice(action):
    print(f"\n[SAFETY GATE] Risky action: {action}")
    text, lang = listen_with_lang("Say YES / はい to confirm, or NO / いいえ to cancel (press Enter to start)...")
    approved = is_affirmative(text)
    print(f"[SAFETY GATE] Heard '{text}' ({lang}) -> {'APPROVED' if approved else 'CANCELLED'}")
    return approved


if __name__ == "__main__":
    listen()