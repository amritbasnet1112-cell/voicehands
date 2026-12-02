"""Trilingual (English / Japanese / Nepali) ASR benchmark ('asr4')."""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import voice
from voice import listen_with_lang
from benchmark.run_asr import edit_dist, norm_en, norm_ja

ALLOWED = ("en", "ja", "ne")

PROMPTS = [
    {"id": "ten1", "lang": "en", "ref": "Click the Apply Filter button"},
    {"id": "ten2", "lang": "en", "ref": "Click the coral circle"},
    {"id": "ten3", "lang": "en", "ref": "Yes, confirm"},
    {"id": "tja1", "lang": "ja", "ref": "フィルター適用ボタンを押して"},
    {"id": "tja2", "lang": "ja", "ref": "赤い丸をクリックして"},
    {"id": "tja3", "lang": "ja", "ref": "いいえ、キャンセルして"},
    {"id": "tne1", "lang": "ne", "ref": "सेभ बटन क्लिक गर्नुहोस्"},
    {"id": "tne2", "lang": "ne", "ref": "रातो गोलो क्लिक गर्नुहोस्"},
    {"id": "tne3", "lang": "ne", "ref": "हो, सुरु गर्नुहोस्"},
]


def norm_ne(s):
    return list(re.sub(r"[\s।॥.,!?\"'()\-]", "", s))


def trilingual_error_rate(ref, hyp, lang):
    if lang == "en":
        r, h = norm_en(ref), norm_en(hyp)
    elif lang == "ja":
        r, h = norm_ja(ref), norm_ja(hyp)
    else:
        r, h = norm_ne(ref), norm_ne(hyp)
    return round(edit_dist(r, h) / max(len(r), 1), 3)


if __name__ == "__main__":
    tag = os.environ.get("VH_TAG", "asr4")
    rows = []
    print(f"VoiceHands Trilingual ASR Benchmark (tag: {tag}) — 9 prompts (3 EN, 3 JA, 3 NE)")
    os.makedirs("logs", exist_ok=True)
    with open("logs/asr_bench.jsonl", "a", encoding="utf-8") as out:
        for p in PROMPTS:
            print(f"\n[{p['id']} | {p['lang']}] Say: {p['ref']}")
            t0 = time.time()
            hyp, det = listen_with_lang("Press Enter to START speaking...", allowed_langs=ALLOWED)
            secs = round(time.time() - t0, 1)
            er = trilingual_error_rate(p["ref"], hyp, p["lang"])
            metric = "WER" if p["lang"] == "en" else "CER"
            rec = {
                "tag": tag,
                "id": p["id"],
                "lang": p["lang"],
                "detected": det,
                "lang_ok": det == p["lang"],
                "ref": p["ref"],
                "hyp": hyp,
                "metric": metric,
                "error_rate": er,
                "seconds": secs,
                "transcribe_seconds": round(voice.LAST_TRANSCRIBE_SECONDS, 1),
            }
            print(f"   -> det={det} | {metric}={er:.3f} | total={secs}s | infer={rec['transcribe_seconds']}s")
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            rows.append(rec)

    print("\n=== TRILINGUAL ASR SUMMARY ===")
    for lang, metric in [("en", "WER"), ("ja", "CER"), ("ne", "CER")]:
        sub = [r for r in rows if r["lang"] == lang]
        lang_ok = sum(r["lang_ok"] for r in sub)
        avg_er = sum(r["error_rate"] for r in sub) / len(sub)
        avg_infer = sum(r["transcribe_seconds"] for r in sub) / len(sub)
        print(f"  {lang.upper()}: lang_acc={lang_ok}/{len(sub)} | avg {metric}={avg_er*100:.1f}% | avg infer={avg_infer:.1f}s")
