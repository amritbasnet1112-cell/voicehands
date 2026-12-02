"""Multi-step dynamic DOM workflow benchmark (search, unlabeled status dot, duplicate buttons + modal)."""

import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("VH_MAX_ITEMS", "90")
os.environ.setdefault("VH_AUTO", "1")

import pyautogui
from pywinauto import Desktop
from run_browser import log_len, actions_since
from main import run

PAGE = os.path.abspath("benchmark/pages/workflow.html")
TARGET = r"(VH Workflow App|DONE:).*Edge"
TAG = os.environ.get("VH_TAG", "wf1")
MODEL = os.environ.get("VH_MODEL", "qwen2.5:7b")

TASKS = [
    {
        "id": "w01",
        "goal": "Click the Search tasks box, type deploy, then click the Apply Filter button",
        "expect": "filtered:deploy",
    },
    {
        "id": "w02",
        "goal": "Click the Status note box, type Ready, then click the Save Note button",
        "expect": "note:Ready",
    },
    {
        "id": "w03",
        "goal": "Click the coral circle, then click the Save Note button",
        "expect": "status:coral+note:",
    },
    {
        "id": "w04",
        "goal": "Click the top Archive button, then click the Confirm Archive button",
        "expect": "archived:backup",
    },
    {
        "id": "w05",
        "goal": "Click the bottom Archive button, then click the Confirm Archive button",
        "expect": "archived:deploy",
    },
]


def find_window():
    return Desktop(backend="uia").window(title_re=TARGET, found_index=0)


def exists():
    try:
        find_window().wrapper_object()
        return True
    except Exception:
        return False


def open_page():
    url = "file:///" + PAGE.replace("\\", "/")
    subprocess.Popen(["cmd", "/c", "start", "", "msedge", "--new-window", url])
    time.sleep(7)


def close_page():
    try:
        find_window().close()
        time.sleep(1.5)
    except Exception:
        pass
    if exists():
        try:
            find_window().set_focus()
            time.sleep(0.5)
            title = Desktop(backend="uia").window(active_only=True).window_text()
            if re.match(TARGET, title):
                pyautogui.hotkey("ctrl", "w")
                time.sleep(1.5)
        except Exception:
            pass


def done_value():
    try:
        title = find_window().window_text()
    except Exception:
        return None
    m = re.match(r"DONE:(.*?)( - |$)", title)
    return m.group(1) if m else None


if __name__ == "__main__":
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    only = sys.argv[2:]
    print(f"Model: {MODEL} | Tag: {TAG} | dynamic multi-step workflow")
    if exists():
        print("A 'VH Workflow App' window is already open. Close it and run again.")
        sys.exit(1)

    os.makedirs("logs", exist_ok=True)
    with open("logs/benchmark.jsonl", "a", encoding="utf-8") as out:
        for task in TASKS:
            if only and task["id"] not in only:
                continue
            for trial in range(trials):
                open_page()
                if not exists():
                    print("SKIPPED (workflow page did not open):", task["id"])
                    continue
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
                got = done_value()
                rec = {
                    "tag": TAG,
                    "mode": "workflow",
                    "page": "workflow",
                    "model": MODEL,
                    "task": task["id"],
                    "trial": trial,
                    "finished": finished,
                    "success": got == task["expect"],
                    "expected": task["expect"],
                    "got": got if got is not None else "(not completed)",
                    "seconds": secs,
                    "actions": actions_since(start),
                }
                print("RESULT:", rec)
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
                close_page()
    print("BENCHMARK COMPLETE")
