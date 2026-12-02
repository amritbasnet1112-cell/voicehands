import json, sys, re, os, time
import pyautogui
from pywinauto import Desktop
from observe import observe
from planner import plan
from act import act, _normalize_keys
import ground

AUTO = os.environ.get("VH_AUTO") == "1"   # benchmark mode: auto-approve risky actions

_RISKY_EN_RE = re.compile(
    r"\b(delete|remove|submit|send|purchase|buy|pay|checkout|format|shutdown|restart)\b"
)
_RISKY_JA = ("削除", "送信", "購入", "決済", "シャットダウン")
_RISKY_HOTKEYS = ({"alt", "f4"}, {"ctrl", "w"}, {"shift", "delete"})


def _find_item(items, target_id):
    el = next((x for x in items if x["id"] == target_id), None)
    if el is None and isinstance(target_id, str) and target_id.strip().isdigit():
        el = next((x for x in items if x["id"] == int(target_id.strip())), None)
    return el


def _action_key(action):
    t = action.get("action")
    if t == "click":
        return json.dumps(["click", str(action.get("id"))])
    if t == "click_desc":
        return json.dumps(["click_desc", (action.get("text") or "").strip().lower()])
    if t == "type":
        return json.dumps(["type", action.get("text") or ""])
    if t in ("hotkey", "press"):
        return json.dumps([t, _normalize_keys(action.get("keys"))])
    if t == "scroll":
        amount = action.get("amount", -500)
        return json.dumps(["scroll", -500 if amount is None else amount])
    return json.dumps([t, action.get("id"), action.get("text"), action.get("keys")])


def _is_risky_action(action, items):
    if action.get("risky"):
        return True
    t = action.get("action")
    if t in ("click", "click_desc"):
        if t == "click":
            el = _find_item(items, action.get("id"))
            label = (el.get("name", "") if el else "") or (action.get("text") or "")
        else:
            label = action.get("text") or ""
        low = label.lower()
        if _RISKY_EN_RE.search(low) or any(w in label for w in _RISKY_JA):
            return True
    elif t in ("hotkey", "press"):
        keys = set(_normalize_keys(action.get("keys")))
        if any(combo.issubset(keys) for combo in _RISKY_HOTKEYS):
            return True
    return False

def active_title():
    try:
        return Desktop(backend="uia").window(active_only=True).window_text()
    except Exception:
        return ""

def _focus_window(title_re):
    if not title_re:
        return
    try:
        win = Desktop(backend="uia").window(title_re=title_re, found_index=0)
        if hasattr(win, "is_minimized") and win.is_minimized():
            win.restore()
        win.set_focus()
        time.sleep(0.4)
    except Exception:
        pass

def run(goal, title_re, max_steps=8, confirm_fn=None):
    history = []
    recent = []
    os.makedirs("logs", exist_ok=True)
    with open("logs/run.jsonl", "a", encoding="utf-8") as log:
        for step in range(max_steps):
            items = observe(title_re=title_re)
            try:
                a = plan(goal, items, history)
            except Exception as e:
                print(step, "PLANNER ERROR:", e)
                history.append({"error": f"planner failed: {e}"})
                continue

            print(step, a)
            log.write(json.dumps({"goal": goal, "step": step, "n_items": len(items),
                                  "action": a}, ensure_ascii=False) + "\n")
            log.flush()

            if not isinstance(a, dict) or not isinstance(a.get("action"), str):
                history.append({"error": "planner returned invalid action"})
                continue

            if a.get("action") == "done":
                print("DONE")
                return True

            key = _action_key(a)
            if key in recent:
                print("LOOP DETECTED: repeated a recent action, stopping")
                return False

            if _is_risky_action(a, items):
                if AUTO:
                    print("RISKY flagged (auto-approved in benchmark mode)")
                else:
                    ok = confirm_fn(a) if confirm_fn else (input("RISKY action. Proceed? (y/n) ").lower() == "y")
                    if not ok:
                        print("Stopped by user")
                        return False
                    _focus_window(title_re)

            if title_re and not re.match(title_re, active_title()):
                print("WRONG WINDOW, skipping action:", active_title())
                history.append({"error": "wrong window focused"})
                continue

            recent.append(key)
            recent = recent[-4:]

            try:
                if a.get("action") == "click_desc":
                    ok, note = ground.click(title_re, a.get("text") or "")
                    print("   grounding:", note)
                    log.write(json.dumps({"goal": goal, "step": step, "n_items": len(items),
                                          "action": {"action": "grounding", "text": note}},
                                         ensure_ascii=False) + "\n")
                    log.flush()
                    if not ok:
                        history.append({"error": "click_desc failed: " + note})
                        continue
                    history.append({"action": "click_desc", "text": a.get("text"),
                                    "result": "the click was performed"})
                else:
                    act(a, items)
                    entry = dict(a)
                    if a.get("action") == "click":
                        el = _find_item(items, a.get("id"))
                        if el:
                            entry["name"] = el.get("name", "")
                        entry["result"] = "the click was performed"
                    else:
                        entry["result"] = "the action was performed"
                    history.append(entry)
            except pyautogui.FailSafeException:
                print("FAILSAFE: stopped by mouse in screen corner")
                raise
            except Exception as e:
                history.append({"error": str(e)})

    print("Step limit reached")
    return False

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python main.py <goal> [title_re]")
        sys.exit(1)
    goal = sys.argv[1]
    title_re = sys.argv[2] if len(sys.argv) > 2 else None
    run(goal, title_re)