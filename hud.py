"""Lightweight always-on-top, non-focus-stealing HUD pill for VoiceHands."""

import os
import queue
import sys
import threading

_STATE_COLORS = {
    "idle": ("#1e293b", "#94a3b8", "IDLE"),
    "listening": ("#1e3a8a", "#93c5fd", "LISTENING"),
    "observing": ("#0f172a", "#cbd5e1", "OBSERVING"),
    "planning": ("#312e81", "#c4b5fd", "PLANNING"),
    "acting": ("#065f46", "#6ee7b7", "ACTING"),
    "confirm": ("#7c2d12", "#fdba74", "SAFETY GATE"),
    "done": ("#14532d", "#86efac", "DONE"),
    "cancelled": ("#7f1d1d", "#fca5a5", "CANCELLED"),
    "stopped": ("#78350f", "#fcd34d", "STOPPED"),
}


class StatusHUD:
    """Thread-safe floating overlay pill; safe no-op when disabled or headless."""

    def __init__(self, enabled=None):
        if enabled is None:
            enabled = os.environ.get("VH_HUD") == "1"
        self.enabled = bool(enabled)
        self._q = queue.Queue()
        self._thread = None
        self._closed = False
        self.last_state = ("idle", "")
        if self.enabled:
            self._start()

    def _start(self):
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _make_click_through(self, hwnd):
        if sys.platform != "win32" or not hwnd:
            return
        try:
            import ctypes

            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            user32 = ctypes.windll.user32
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            )
        except Exception:
            pass

    def _run_loop(self):
        try:
            import tkinter as tk

            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            try:
                root.attributes("-alpha", 0.9)
            except Exception:
                pass
            root.configure(bg="#1e293b", padx=14, pady=8)

            sw = root.winfo_screenwidth()
            root.geometry(f"+{max(20, sw - 380)}+24")

            badge = tk.Label(
                root, text="VoiceHands · IDLE", fg="#94a3b8", bg="#1e293b",
                font=("Segoe UI", 10, "bold"), anchor="w",
            )
            badge.pack(fill="x")
            detail_lbl = tk.Label(
                root, text="Ready", fg="#e2e8f0", bg="#1e293b",
                font=("Segoe UI", 9), anchor="w",
            )
            detail_lbl.pack(fill="x")
            root.update_idletasks()
            self._make_click_through(root.winfo_id())

            def poll():
                if self._closed:
                    root.destroy()
                    return
                try:
                    while True:
                        state, detail = self._q.get_nowait()
                        if state == "__close__":
                            root.destroy()
                            return
                        bg, fg, tag = _STATE_COLORS.get(state, _STATE_COLORS["idle"])
                        root.configure(bg=bg)
                        badge.configure(text=f"VoiceHands · {tag}", fg=fg, bg=bg)
                        detail_lbl.configure(text=(detail or "")[:46], bg=bg)
                except queue.Empty:
                    pass
                root.after(80, poll)

            root.after(80, poll)
            root.mainloop()
        except Exception:
            self.enabled = False

    def set_status(self, state, detail=""):
        self.last_state = (state, detail)
        if self.enabled and not self._closed:
            self._q.put((state, detail))

    def close(self):
        self._closed = True
        if self.enabled:
            self._q.put(("__close__", ""))
