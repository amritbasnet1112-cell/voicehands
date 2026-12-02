import time
import pyautogui
import pyperclip

pyautogui.FAILSAFE = True   # move mouse to a screen corner to stop everything
pyautogui.PAUSE = 0.3

_KEY_ALIASES = {"control": "ctrl", "return": "enter", "del": "delete", "esc": "escape"}


def _normalize_keys(raw_keys):
    """Normalize key specs (str or list of str) to lowercase pyautogui key names."""
    if not raw_keys:
        return []
    parts = [raw_keys] if isinstance(raw_keys, str) else list(raw_keys)
    out = []
    for item in parts:
        for k in str(item).split("+"):
            norm = k.strip().lower()
            if norm:
                out.append(_KEY_ALIASES.get(norm, norm))
    return out


def act(action, items):
    t = action.get("action")
    if t == "click":
        target_id = action.get("id")
        el = next((x for x in items if x["id"] == target_id), None)
        if el is None and isinstance(target_id, str) and target_id.strip().isdigit():
            el = next((x for x in items if x["id"] == int(target_id.strip())), None)
        if el is None:
            raise ValueError(f"Element id {target_id!r} not found")
        l, top, r, b = el["box"]
        pyautogui.click((l + r) // 2, (top + b) // 2)
    elif t == "type":
        text = action.get("text")
        if text is None:
            raise ValueError("type action missing text")
        try:
            prev = pyperclip.paste()
        except Exception:
            prev = None
        pyperclip.copy(str(text))
        pyautogui.hotkey("ctrl", "v")
        if prev is not None:
            time.sleep(0.15)
            try:
                pyperclip.copy(prev)
            except Exception:
                pass
    elif t == "hotkey":
        keys = _normalize_keys(action.get("keys"))
        if not keys:
            raise ValueError("hotkey action missing keys")
        pyautogui.hotkey(*keys)
    elif t == "press":
        keys = _normalize_keys(action.get("keys"))
        if not keys:
            raise ValueError("press action missing keys")
        if len(keys) > 1:
            pyautogui.hotkey(*keys)
        else:
            pyautogui.press(keys[0])
    elif t == "scroll":
        amount = action.get("amount", -500)
        if amount is None:
            amount = -500
        pyautogui.scroll(int(amount))
    else:
        raise ValueError(f"Unsupported action: {t!r}")
    time.sleep(0.5)