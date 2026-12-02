"""Multi-step native Windows 11 Calculator ('calc.exe') benchmark."""

import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("VH_MAX_ITEMS", "90")

import pyautogui
from pywinauto import Desktop
from run_browser import log_len, actions_since
from main import run

TARGET = r".*(Calculator|電卓).*"
TAG = os.environ.get("VH_TAG", "calc1")
MODEL = os.environ.get("VH_MODEL", "qwen2.5:7b")

TASKS = [
    {"id": "c01", "goal": "Click Seven, click Plus, click Eight, then click Equals", "expect": "15"},
    {"id": "c02", "goal": "Click Nine, click Multiply by, click Six, then click Equals", "expect": "54"},
    {"id": "c03", "goal": "Click Four, click Two, click Minus, click Seven, then click Equals", "expect": "35"},
]


def find_calc():
    return Desktop(backend="uia").window(title_re=TARGET, found_index=0)


def exists():
    try:
        find_calc().wrapper_object()
        return True
    except Exception:
        return False


def open_calc():
    if not exists():
        subprocess.Popen(["calc.exe"])
        time.sleep(3.5)
    win = find_calc()
    win.set_focus()
    time.sleep(0.5)
    pyautogui.press("escape")
    time.sleep(0.3)


def read_display():
    win = find_calc()
    for el in win.descendants():
        try:
            name = (el.element_info.name or "").strip()
            m = re.search(r"(?:Display is|表示は)\s*([-0-9.,]+)", name)
            if m:
                return m.group(1).replace(",", "")
        except Exception:
            continue
    return ""


if __name__ == "__main__":
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    only = sys.argv[2:]
    print(f"Model: {MODEL} | Tag: {TAG} | native Windows Calculator")
    os.makedirs("logs", exist_ok=True)
    with open("logs/benchmark.jsonl", "a", encoding="utf-8") as out:
        for task in TASKS:
            if only and task["id"] not in only:
                continue
            for trial in range(trials):
                open_calc()
                start = log_len()
                t0 = time.time()
                try:
                    finished = run(task["goal"], TARGET, max_steps=10)
                except pyautogui.FailSafeException:
                    print("FAILSAFE: stopped by mouse in screen corner")
                    raise
                except Exception as e:
                    finished = False
                    print("ERROR:", e)
                secs = round(time.time() - t0, 1)
                got = read_display()
                rec = {
                    "tag": TAG,
                    "mode": "uia",
                    "page": "calculator",
                    "model": MODEL,
                    "task": task["id"],
                    "trial": trial,
                    "finished": finished,
                    "success": got == task["expect"],
                    "expected": task["expect"],
                    "got": got,
                    "seconds": secs,
                    "actions": actions_since(start),
                }
                print("RESULT:", rec)
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
    print("BENCHMARK COMPLETE")
