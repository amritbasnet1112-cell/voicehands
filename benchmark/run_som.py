"""Benchmark Set-of-Mark ('som' and 'hybrid-som') grounding against mixed and hard pages."""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pyautogui
import ground
import run_mixed as rm
import run_hard as rh

SUITES = {
    "mixed": {
        "target": rm.TARGET,
        "open": rm.open_page,
        "close": rm.close_page,
        "exists": rm.exists,
        "title": rm.page_title,
        "clicked": rm.clicked_value,
        "tasks": rm.TASKS,
    },
    "hard": {
        "target": rh.TARGET,
        "open": rh.open_page,
        "close": rh.close_page,
        "exists": rh.exists,
        "title": rh.page_title,
        "clicked": rh.clicked_value,
        "tasks": rh.TASKS,
    },
}

MODES = ("som", "hybrid-som")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "hybrid-som"
    suite_name = sys.argv[2] if len(sys.argv) > 2 else "mixed"
    trials = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    if mode not in MODES or suite_name not in SUITES:
        print("Usage: python benchmark\\run_som.py <som|hybrid-som> [mixed|hard] [trials]")
        sys.exit(1)

    tag = os.environ.get("VH_TAG", "som1")
    suite = SUITES[suite_name]
    print(f"Mode: {mode} | Suite: {suite_name} | Tag: {tag}")
    if suite["exists"]():
        print("Target test window is already open. Close it and run again.")
        sys.exit(1)

    os.makedirs("logs", exist_ok=True)
    with open("logs/benchmark.jsonl", "a", encoding="utf-8") as out:
        for task in suite["tasks"]:
            for trial in range(trials):
                suite["open"]()
                if not suite["exists"]():
                    print("SKIPPED (test page did not open):", task["id"])
                    continue
                t0 = time.time()
                try:
                    finished, note = ground.click(suite["target"], task["goal"], mode=mode)
                except pyautogui.FailSafeException:
                    print("FAILSAFE: stopped by mouse in screen corner")
                    raise
                except Exception as e:
                    finished, note = False, f"error:{e}"
                    print("ERROR:", e)
                secs = round(time.time() - t0, 1)
                got = suite["clicked"](suite["title"]())
                rec = {
                    "tag": tag,
                    "mode": mode,
                    "page": suite_name,
                    "model": mode,
                    "task": task["id"],
                    "trial": trial,
                    "finished": finished,
                    "success": got == task["expect"],
                    "expected": task["expect"],
                    "got": got if got is not None else "(nothing clicked)",
                    "seconds": secs,
                    "actions": [note],
                }
                print("RESULT:", rec)
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
                suite["close"]()
    print("BENCHMARK COMPLETE")
