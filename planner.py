import json
import os
import ollama

PLANNER = os.environ.get("VH_MODEL", "qwen2.5:7b")

SYSTEM = """You control a Windows PC. You get a goal, a numbered list of UI elements,
the actions already taken, and a hint. Reply with ONE JSON object only:
{"action":"click|click_desc|type|hotkey|press|scroll|done","id":int,"text":str,"keys":[str],"risky":bool}

Rules:
- click needs "id" from the list. type needs "text".
- If the element you need is in the list with a clear name, use click with its id.
- click_desc needs "text": a short description of the target, like "the star icon". Use click_desc when the element you need is NOT in the list (for example an unlabeled shape, icon or image), or when several listed elements share the same name.
- hotkey needs "keys" with a combination, e.g. ["ctrl","a"].
- press needs "keys" with exactly ONE key, e.g. ["enter"] or ["delete"].
- Typing goes into the focused element, so click the text area first, then type.
- Set risky=true only for deleting files, sending messages, purchases, or submitting forms. Editing text is not risky.
- Never click Close, Minimize, Maximize, or tabs. The typing area is named "(text area)".
- Each reply must be the NEXT step. Never repeat the last action.
- When every step of the goal has been done, reply {"action":"done"}.

Example for the goal "Click the text area and type hi":
Actions so far: []  -> {"action":"click","id":1,"text":"","keys":[],"risky":false}
Actions so far: [click id 1]  -> {"action":"type","id":1,"text":"hi","keys":[],"risky":false}
Actions so far: [click id 1, type "hi"]  -> {"action":"done"}

Example for the goal "Click the text area, press the end key, then type ok":
Actions so far: []  -> {"action":"click","id":1,"text":"","keys":[],"risky":false}
Actions so far: [click id 1]  -> {"action":"press","id":1,"text":"","keys":["end"],"risky":false}
Actions so far: [click id 1, press end]  -> {"action":"type","id":1,"text":"ok","keys":[],"risky":false}
Actions so far: [click id 1, press end, type "ok"]  -> {"action":"done"}

Example for the goal "Click the Save button" when element 12 is named "Save":
Actions so far: []  -> {"action":"click","id":12,"text":"","keys":[],"risky":false}
Actions so far: [click id 12 "Save"]  -> {"action":"done"}

Example for the goal "Click the star icon" when no element in the list is named like a star:
Actions so far: []  -> {"action":"click_desc","id":0,"text":"the star icon","keys":[],"risky":false}
Actions so far: [click_desc "the star icon"]  -> {"action":"done"}"""

def _parse_action(raw):
    """Parse a single action dict from model output, recovering from fenced/wrapped JSON."""
    text = (raw or "").strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"Planner returned invalid JSON: {text[:200]!r}")
        obj = json.loads(text[start:end + 1])

    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        obj = obj[0]
    if not isinstance(obj, dict):
        raise ValueError(f"Planner returned non-object JSON: {text[:200]!r}")
    return obj


def format_history_entry(h):
    """Format a history dict into the concise notation used by SYSTEM few-shot examples."""
    if not isinstance(h, dict):
        return str(h)
    if "error" in h:
        return f"error: {h['error']}"
    t = h.get("action", "")
    if t == "click":
        name = (h.get("name") or "").strip()
        if name and name != "(text area)":
            return f'click id {h.get("id")} "{name}"'
        return f'click id {h.get("id")}'
    if t == "click_desc":
        return f'click_desc "{h.get("text", "")}"'
    if t == "type":
        return f'type "{h.get("text", "")}"'
    if t in ("press", "hotkey"):
        keys = "+".join(str(k) for k in (h.get("keys") or []))
        return f"{t} {keys}".strip()
    if t == "scroll":
        return f'scroll {h.get("amount", -500)}'
    return json.dumps(h, ensure_ascii=False)


def format_history_list(history):
    mode = os.environ.get("VH_HISTORY_FORMAT", "compact").lower()
    recent = history[-6:]
    if mode == "raw":
        return json.dumps(recent, ensure_ascii=False)
    if not recent:
        return "[]"
    return "[" + ", ".join(format_history_entry(h) for h in recent) + "]"


def plan(goal, items, history):
    mode = os.environ.get("VH_HISTORY_FORMAT", "compact").lower()
    done = [h for h in history if isinstance(h, dict) and "error" not in h]
    if done:
        last = done[-1]
        last_str = (json.dumps(last, ensure_ascii=False)
                    if mode == "raw" else format_history_entry(last))
        state_note = f" UI update: {last['state_change']}." if last.get("state_change") else ""
        hint = (f"Your last successful action was {last_str}.{state_note} "
                "Do NOT repeat it. Choose the next step, or done if the goal is complete.")
    else:
        hint = "No actions taken yet. Choose the first step."
    msg = (f"Goal: {goal}\n"
           f"Actions so far: {format_history_list(history)}\n"
           f"Hint: {hint}\n"
           f"Elements: {json.dumps(items, ensure_ascii=False)}")
    out = ollama.chat(
        model=PLANNER, format="json",
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": msg}],
        options={"temperature": 0},
    )
    return _parse_action(out["message"]["content"])