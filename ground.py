import os, re, io, json, time
import pyautogui
import ollama
from PIL import ImageGrab, Image
from pywinauto import Desktop
import som

VLM = os.environ.get("VH_VLM", "qwen2.5vl:7b")
IN_W = 1176        # vision input width that gave exact coordinates in my checks
TOP_FRAC = 0.17    # never click in the browser toolbar area
CLICKABLE = ("Button", "Hyperlink", "MenuItem", "CheckBox", "RadioButton",
             "TabItem", "ListItem", "Edit")

def _window(title_re):
    if title_re:
        return Desktop(backend="uia").window(title_re=title_re, found_index=0)
    return Desktop(backend="uia").window(active_only=True)

def _box(win):
    r = win.rectangle()
    sw, sh = pyautogui.size()
    return max(r.left, 0), max(r.top, 0), min(r.right, sw), min(r.bottom, sh)

def _active_ok(title_re):
    if not title_re:
        return True
    try:
        t = Desktop(backend="uia").window(active_only=True).window_text()
    except Exception:
        return False
    return re.match(title_re, t) is not None

def _is_browser_title(title):
    t = (title or "").rstrip()
    return (any(b in t for b in ("Microsoft Edge", "Google Chrome", "Mozilla Firefox", "Brave"))
            or t.endswith(("Edge", "Chrome", "Firefox", "Brave")))


def _name_in_desc(name, desc_lower):
    if len(name) < 2:
        return False
    if name.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", desc_lower) is not None
    return name.lower() in desc_lower


def _uia_match(win, desc, box, top_frac=TOP_FRAC):
    """Clickable elements whose accessible name appears in the description.
    Returns (name, cx, cy, n) for the longest matching name; n = how many elements share it."""
    left, top, right, bottom = box
    limit = top + top_frac * (bottom - top)
    d = desc.lower()
    found = []
    for el in win.descendants():
        try:
            if not el.is_visible():
                continue
            info = el.element_info
            name = (info.name or "").strip()
            if not _name_in_desc(name, d):
                continue
            if str(info.control_type) not in CLICKABLE:
                continue
            r = el.rectangle()
            cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            if left <= cx <= right and limit <= cy <= bottom:
                found.append((name, cx, cy))
        except Exception:
            continue
    if not found:
        return None
    max_len = max(len(f[0]) for f in found)
    top_hits = [f for f in found if len(f[0]) == max_len]
    best = top_hits[0]
    return best[0], best[1], best[2], len(top_hits)

def _extract_box(obj):
    if not isinstance(obj, dict):
        return None
    for key in ("bbox_2d", "box_2d", "bbox"):
        val = obj.get(key)
        if isinstance(val, (list, tuple)) and len(val) == 4:
            try:
                return [float(v) for v in val]
            except Exception:
                return None
    return None

def _vision_point(img, desc):
    goal = desc if desc.lower().startswith("click") else "Click " + desc
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    prompt = (f'The goal is: "{goal}". This is a screenshot of a web page. '
              "Find the single element that should be clicked to achieve the goal, "
              "and output its bounding box in JSON format, like "
              '[{"bbox_2d": [x1, y1, x2, y2], "label": "what it is"}].')
    out = ollama.chat(model=VLM, options={"temperature": 0},
                      messages=[{"role": "user", "content": prompt,
                                 "images": [buf.getvalue()]}])
    text = out["message"]["content"]
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            box = _extract_box(item)
            if box is not None:
                return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, text
    except Exception:
        pass
    for chunk in re.findall(r"\{[^{}]*\}", text):
        try:
            box = _extract_box(json.loads(chunk))
        except Exception:
            continue
        if box is not None:
            return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, text
    return None, None, text

def click(title_re, desc, mode=None):
    """Click target described by desc using mode ('hybrid-safe', 'hybrid-som', 'som', 'vision', 'uia')."""
    mode = (mode or os.environ.get("VH_GROUND_MODE", "hybrid-safe")).lower()
    win = _window(title_re)
    if hasattr(win, "is_minimized") and win.is_minimized():
        win.restore()
    win.set_focus()
    time.sleep(0.8)
    box = _box(win)
    left, top, right, bottom = box
    if right <= left or bottom <= top:
        return False, "window:not-visible"

    top_frac = TOP_FRAC if _is_browser_title(win.window_text()) else 0.0
    note = ""

    if mode in ("uia", "hybrid-safe", "hybrid-som"):
        hit = _uia_match(win, desc, box, top_frac=top_frac)
        if hit and (hit[3] == 1 or mode == "uia"):
            name, cx, cy, _ = hit
            if not _active_ok(title_re):
                return False, "uia:wrong-window"
            pyautogui.click(cx, cy)
            time.sleep(1.0)
            return True, f"uia:{name}@({cx},{cy})"
        if mode == "uia":
            return False, "uia:no-match"
        if hit:
            note = f"ambiguous:{hit[0]}x{hit[3]}->"

    shot = ImageGrab.grab(bbox=box).convert("RGB")
    w0, h0 = shot.size
    if w0 <= 0 or h0 <= 0:
        return False, note + "vision:empty-capture"

    if mode in ("som", "hybrid-som"):
        regions = som.propose_regions(win, shot, box, top_frac=top_frac)
        if regions:
            marked = som.draw_marks(shot, regions, in_w=IN_W)
            try:
                mark_id, raw_som = som.ask_som(marked, desc, len(regions), vlm=VLM)
            except Exception as e:
                return False, note + f"som:error:{e}"
            print("   som answer:", raw_som.replace("\n", " ")[:160])
            if mark_id is not None:
                x0, y0, x1, y1 = regions[mark_id - 1]
                rx, ry = left + (x0 + x1) // 2, top + (y0 + y1) // 2
                if not _active_ok(title_re):
                    return False, note + "som:wrong-window"
                pyautogui.click(int(rx), int(ry))
                time.sleep(1.0)
                return True, note + f"som:#{mark_id}@({rx},{ry})"
            note += "som:miss->"
        else:
            note += "som:no-regions->"

    H = max(28, round(h0 * IN_W / w0 / 28) * 28)
    img = shot.resize((IN_W, H), Image.LANCZOS)
    try:
        x, y, raw = _vision_point(img, desc)
    except Exception as e:
        return False, note + f"vision:error:{e}"
    print("   vision answer:", raw.replace("\n", " ")[:160])
    if x is None:
        return False, note + "vision:no-answer"
    if not (0 <= x <= IN_W and top_frac * H <= y <= H):
        return False, note + f"vision:refused ({x:.0f},{y:.0f})"
    if not _active_ok(title_re):
        return False, note + "vision:wrong-window"
    rx, ry = left + x * w0 / IN_W, top + y * h0 / H
    pyautogui.click(int(rx), int(ry))
    time.sleep(1.0)
    return True, note + f"vision:click({rx:.0f},{ry:.0f})"