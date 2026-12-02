"""Set-of-Mark (SoM) visual grounding for VoiceHands.

Proposes candidate clickable regions from both the UIA accessibility tree and
connected foreground visual components (catching unlabeled shapes, icons, and
canvases), overlays numbered [1]..[N] tags on the screenshot, and asks the
local VLM to select a tag number instead of regressing raw pixel coordinates.
"""

from collections import deque
import io
import json
import os
import re
import ollama
from PIL import Image

try:
    from PIL import ImageDraw
except ImportError:
    ImageDraw = None

CLICKABLE = ("Button", "Hyperlink", "MenuItem", "CheckBox", "RadioButton",
             "TabItem", "ListItem", "Edit")


def _iou(a, b):
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0, ix1 - ix0), max(0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (area_a + area_b - inter)


def _dedup_boxes(boxes, iou_thresh=0.45):
    kept = []
    for box in boxes:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        area = (box[2] - box[0]) * (box[3] - box[1])
        duplicate = False
        for k in kept:
            if _iou(box, k) >= iou_thresh:
                duplicate = True
                break
            k_area = (k[2] - k[0]) * (k[3] - k[1])
            if k[0] <= cx <= k[2] and k[1] <= cy <= k[3] and 0.4 <= (area / max(1, k_area)) <= 2.5:
                duplicate = True
                break
        if not duplicate:
            kept.append(box)
    return kept


def _uia_boxes(win, win_box, top_frac):
    left, top, right, bottom = win_box
    w0, h0 = right - left, bottom - top
    y_min = int(top_frac * h0)
    max_area = 0.6 * w0 * max(1, h0 - y_min)
    out = []
    if win is None:
        return out
    for el in win.descendants():
        try:
            if not el.is_visible():
                continue
            info = el.element_info
            if str(info.control_type) not in CLICKABLE:
                continue
            r = el.rectangle()
            x0, y0 = max(0, r.left - left), max(y_min, r.top - top)
            x1, y1 = min(w0, r.right - left), min(h0, r.bottom - top)
            bw, bh = x1 - x0, y1 - y0
            if bw >= 14 and bh >= 14 and bw * bh <= max_area:
                out.append((int(x0), int(y0), int(x1), int(y1)))
        except Exception:
            continue
    return out


def _visual_boxes(shot_rgb, top_frac, stride=4):
    """Detect non-background connected regions (unlabeled shapes, icons, canvases)."""
    if not hasattr(shot_rgb, "getdata"):
        return []
    w0, h0 = shot_rgb.size
    gw, gh = max(1, w0 // stride), max(1, h0 // stride)
    small = shot_rgb.resize((gw, gh))
    pixels = list(small.getdata())
    if len(pixels) != gw * gh:
        return []

    gy_min = int(gh * top_frac)
    content_pixels = pixels[gy_min * gw:]
    if not content_pixels:
        return []

    # Estimate dominant background color via channel medians of sampled content pixels
    sample = content_pixels[::max(1, len(content_pixels) // 400)]
    rs = sorted(p[0] for p in sample)
    gs = sorted(p[1] for p in sample)
    bs = sorted(p[2] for p in sample)
    mid = len(sample) // 2
    bg = (rs[mid], gs[mid], bs[mid])

    fg = [
        (abs(p[0] - bg[0]) + abs(p[1] - bg[1]) + abs(p[2] - bg[2])) > 38
        for p in pixels
    ]
    visited = [False] * (gw * gh)
    max_area = 0.35 * w0 * max(1, h0 - int(top_frac * h0))
    boxes = []

    for sy in range(gy_min, gh):
        row_off = sy * gw
        for sx in range(gw):
            idx = row_off + sx
            if not fg[idx] or visited[idx]:
                continue
            visited[idx] = True
            q = deque([(sx, sy)])
            min_x = max_x = sx
            min_y = max_y = sy
            count = 0
            while q:
                cx, cy = q.popleft()
                count += 1
                if cx < min_x:
                    min_x = cx
                if cx > max_x:
                    max_x = cx
                if cy < min_y:
                    min_y = cy
                if cy > max_y:
                    max_y = cy
                for ny in (cy - 1, cy, cy + 1):
                    if ny < gy_min or ny >= gh:
                        continue
                    noff = ny * gw
                    for nx in (cx - 1, cx, cx + 1):
                        if 0 <= nx < gw:
                            nidx = noff + nx
                            if fg[nidx] and not visited[nidx]:
                                visited[nidx] = True
                                q.append((nx, ny))
            if count < 6:
                continue
            x0, y0 = min_x * stride, min_y * stride
            x1, y1 = min(w0, (max_x + 1) * stride), min(h0, (max_y + 1) * stride)
            bw, bh = x1 - x0, y1 - y0
            if bw >= 20 and bh >= 16 and bw * bh <= max_area:
                boxes.append((x0, y0, x1, y1))
    return boxes


def propose_regions(win, shot_rgb, win_box, top_frac=0.17, max_marks=24):
    """Return up to max_marks sorted (x0, y0, x1, y1) boxes in shot_rgb coordinates."""
    candidates = _uia_boxes(win, win_box, top_frac) + _visual_boxes(shot_rgb, top_frac)
    deduped = _dedup_boxes(candidates)
    deduped.sort(key=lambda b: (b[1] // 48, b[0]))
    return deduped[:max_marks]


def draw_marks(shot_rgb, regions, in_w=1176):
    """Resize shot_rgb to width in_w and draw numbered [1]..[N] Set-of-Mark badges."""
    w0, h0 = shot_rgb.size
    H = max(28, round(h0 * in_w / w0 / 28) * 28)
    resample = getattr(Image, "LANCZOS", 1)
    canvas = shot_rgb.resize((in_w, H), resample)
    if ImageDraw is None or not hasattr(canvas, "im"):
        return canvas

    sx, sy = in_w / w0, H / h0
    draw = ImageDraw.Draw(canvas)
    for idx, (x0, y0, x1, y1) in enumerate(regions, 1):
        rx0, ry0 = int(x0 * sx), int(y0 * sy)
        rx1, ry1 = int(x1 * sx), int(y1 * sy)
        draw.rectangle((rx0, ry0, rx1, ry1), outline=(210, 0, 180), width=2)
        tag = str(idx)
        tw = max(18, 8 * len(tag) + 10)
        th = 18
        bx0 = max(0, min(rx0, in_w - tw))
        by0 = max(0, ry0 - th if ry0 >= th else ry0)
        draw.rectangle((bx0, by0, bx0 + tw, by0 + th), fill=(25, 25, 25), outline=(255, 230, 0))
        draw.text((bx0 + 5, by0 + 3), tag, fill=(255, 235, 59))

    if os.environ.get("VH_SAVE_SOM") == "1":
        os.makedirs("logs", exist_ok=True)
        canvas.save("logs/som_latest.png")
    return canvas


def parse_som_answer(text, n_marks):
    """Extract 1-based mark integer from VLM output (returns None if 0 or invalid)."""
    raw = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    for candidate in (cleaned, *re.findall(r"\{[^{}]*\}", raw)):
        try:
            obj = json.loads(candidate)
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                obj = obj[0]
            if isinstance(obj, dict) and "mark" in obj:
                m = int(obj["mark"])
                return m if 1 <= m <= n_marks else None
        except Exception:
            continue
    m_re = re.search(r'"mark"\s*:\s*(\d+)', raw)
    if m_re:
        m = int(m_re.group(1))
        return m if 1 <= m <= n_marks else None
    return None


def ask_som(marked_img, desc, n_marks, vlm=None):
    vlm = vlm or os.environ.get("VH_VLM", "qwen2.5vl:7b")
    goal = desc if desc.lower().startswith("click") else "Click " + desc
    buf = io.BytesIO()
    marked_img.save(buf, format="PNG")
    prompt = (
        f'The goal is: "{goal}". Candidate UI elements in this screenshot are '
        f"annotated with yellow-on-black numbered tags from 1 to {n_marks}. "
        "Identify the single tag number whose bounding box best matches the goal, "
        'and reply with JSON only: {"mark": <number>, "label": "what it is"}. '
        'If none of the numbered boxes matches the goal, reply {"mark": 0}.'
    )
    out = ollama.chat(
        model=vlm,
        options={"temperature": 0},
        messages=[{"role": "user", "content": prompt, "images": [buf.getvalue()]}],
    )
    text = out["message"]["content"]
    return parse_som_answer(text, n_marks), text
