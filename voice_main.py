import argparse
import json
import os
import re
import sys
import pyautogui
from voice import listen_with_lang, confirm_voice
from main import run

DEFAULT_TARGET = ".*- Notepad"
EXIT_COMMANDS = {"quit", "exit", "stop", "終了", "終わり", "やめる"}


def _is_exit_command(text):
    clean = re.sub(r"[.!?,。、！？\s]+", " ", (text or "").lower()).strip()
    return clean in EXIT_COMMANDS


def run_once(target, max_steps=8):
    text, lang = listen_with_lang()
    os.makedirs("logs", exist_ok=True)
    with open("logs/asr.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"lang": lang, "heard": text, "target": target}, ensure_ascii=False) + "\n")
    if not text:
        print("Nothing heard.")
        return True
    if _is_exit_command(text):
        print("Exit command heard.")
        return False
    run(text, target, max_steps=max_steps, confirm_fn=confirm_voice)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VoiceHands voice-controlled Windows agent")
    parser.add_argument("target", nargs="?", default=DEFAULT_TARGET,
                        help=f"Target window title regex (default: {DEFAULT_TARGET!r})")
    parser.add_argument("--loop", action="store_true",
                        help="Keep listening for commands until Ctrl+C or 'quit'/'exit'/'終了'")
    parser.add_argument("--max-steps", type=int, default=8,
                        help="Maximum planner steps per voice command (default: 8)")
    args = parser.parse_args()

    print(f"VoiceHands ready (target window: {args.target})")
    try:
        while True:
            keep_going = run_once(args.target, max_steps=args.max_steps)
            if not args.loop or not keep_going:
                break
    except (pyautogui.FailSafeException, KeyboardInterrupt):
        print("\nVoiceHands stopped.")
        sys.exit(0)
    except Exception as e:
        print(f"VoiceHands stopped with error: {e}")
        sys.exit(1)