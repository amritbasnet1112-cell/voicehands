"""Local Windows SAPI5 Text-to-Speech helper (zero external cloud calls).

Uses pywin32's SAPI.SpVoice when available on Windows and degrades to a silent
no-op on non-Windows platforms or when disabled.
"""

import os

_LANG_HEX = {
    "en": "409",  # English (US)
    "ja": "411",  # Japanese
}


def is_enabled(enabled=None):
    if enabled is not None:
        return bool(enabled)
    return os.environ.get("VH_TTS") == "1"


def _select_voice(sp_voice, lang):
    code = _LANG_HEX.get((lang or "en").lower())
    if not code:
        return
    try:
        voices = sp_voice.GetVoices()
        for i in range(voices.Count):
            v = voices.Item(i)
            desc = str(v.GetDescription()).lower()
            attr = str(v.GetAttribute("Language")).lower()
            if attr.endswith(code) or (lang == "ja" and ("japanese" in desc or "haruka" in desc or "ayumi" in desc)):
                sp_voice.Voice = v
                return
    except Exception:
        pass


def speak(text, lang="en", enabled=None, async_play=False):
    """Speak text locally via Windows SAPI5 if enabled. Returns True if spoken."""
    if not text or not is_enabled(enabled):
        return False
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        sp = win32com.client.Dispatch("SAPI.SpVoice")
        _select_voice(sp, lang)
        flags = 1 if async_play else 0  # 1 = SVSFlagsAsync
        sp.Speak(str(text), flags)
        return True
    except Exception:
        return False
