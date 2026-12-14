"""Rebuild the results table in README.md from logs/benchmark.jsonl.

python make_readme.py           # print the table
python make_readme.py --write   # replace the table inside README.md (nothing else is touched)
"""
import json
import statistics as st
import sys
from collections import defaultdict

EXPERIMENTS = [
    ("v5", "Notepad, 8 typing tasks, LLM planner on the UIA tree"),
    ("bu1", "Edge form page, 3 tasks, LLM planner on the UIA tree"),
    ("hu1", "Edge page with unlabeled shapes, 4 tasks, LLM planner on the UIA tree"),
    ("hv1", "Same unlabeled page, screenshot-only (vision model)"),
    ("mx1", "Edge page, 3 labeled buttons + 3 unlabeled squares, grounding modes"),
    ("dp1", "Duplicate-label page A, grounding modes"),
    ("dp2", "Duplicate-label page B (unseen), grounding modes"),
    ("dp3", "Page A re-run with hybrid-safe (fix was designed on this page)"),
    ("mp1", "Mixed page (dev), end-to-end planner loop + hybrid-safe"),
    ("mp2", "Mixed page (dev), uniform action feedback + done rule (regressed)"),
    ("mp3", "Mixed page (dev), element name in history + 1-step click example"),
    ("unseen1", "Unseen mixed2 page (new labels, circles, flipped layout), no prompt change"),
]

HEADER = "| Experiment | Tag | Model or mode | Tasks | Runs | Correct | Clean stop | Median s |"


def build_table(log_path="logs/benchmark.jsonl"):
    with open(log_path, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    out = [HEADER, "|---|---|---|---|---|---|---|---|"]
    for tag, desc in EXPERIMENTS:
        groups = defaultdict(list)
        for r in rows:
            if r.get("tag") == tag:
                groups[r.get("model", "qwen2.5:7b")].append(r)
        first = True
        for model, rs in sorted(groups.items()):
            ok = sum(bool(r["success"]) for r in rs)
            tasks = len({r["task"] for r in rs})
            med = st.median(r["seconds"] for r in rs)
            if any("finished" in r for r in rs):
                fin = f"{sum(bool(r.get('finished')) for r in rs)}/{len(rs)}"
            else:
                fin = "—"
            label = desc if first else ""
            first = False
            out.append(f"| {label} | {tag} | {model} | {tasks} | {len(rs)} | {ok}/{len(rs)} | {fin} | {med:.0f} |")
    return "\n".join(out)


def update_readme(table, readme_path="README.md"):
    with open(readme_path, encoding="utf-8", newline="") as f:
        text = f.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    start = next((i for i, l in enumerate(lines) if l.startswith(HEADER)), None)
    if start is None:
        raise SystemExit("Results table not found in README.md")
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    lines[start:end] = table.split("\n")
    with open(readme_path, "w", encoding="utf-8", newline="") as f:
        f.write(nl.join(lines))


if __name__ == "__main__":
    table = build_table()
    print(table)
    if "--write" in sys.argv:
        update_readme(table)
        print("\nUpdated the table in README.md")