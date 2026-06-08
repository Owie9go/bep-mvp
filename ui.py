"""
ui.py — tkinter UI met Floor- en Debug-mode.

Floor: groot, contrastrijk, weinig afleiding.
Debug: live STT, status, VU-meter, matches, recente reacties, knoppen.

Thread-safety: alle UI-updates worden via self.root.after(0, ...) op de mainloop
gepland, zodat de audio-/STT-/TTS-threads veilig kunnen aanroepen.
"""

from __future__ import annotations

import logging
import time
import tkinter as tk
import tkinter.font as tkfont
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional

log = logging.getLogger("bep.ui")


@dataclass
class UICallbacks:
    on_toggle_noise: Callable[[], None]
    on_test_mic: Callable[[], None]
    on_test_tts: Callable[[], None]
    on_quit: Callable[[], None]


STATUS_COLORS = {
    "IDLE":       "#888888",
    "LISTENING":  "#33cc66",
    "PROCESSING": "#ffaa00",
    "SPEAKING":   "#3399ff",
    "ERROR":      "#ff4444",
}


class BepUI:
    def __init__(self, callbacks: UICallbacks):
        self.cb = callbacks
        self.root = tk.Tk()
        self.root.title("Bep")
        self.root.configure(bg="black")
        self.root.geometry("1280x800")
        self._fullscreen = True
        self.root.attributes("-fullscreen", True)

        self._debug = False
        self._status = "IDLE"
        self._level = 0.0
        self._noise_cancel = True
        self._mic_on = True
        self._recent: deque = deque(maxlen=3)

        self._build_floor()
        self._build_debug()
        self._show_floor()

        # Key bindings
        self.root.bind("<Escape>", lambda e: self._exit_fullscreen())
        self.root.bind("<F11>",    lambda e: self._enter_fullscreen())
        self.root.bind("<KeyPress-d>", lambda e: self._toggle_debug())
        self.root.bind("<KeyPress-D>", lambda e: self._toggle_debug())
        self.root.bind("<KeyPress-n>", lambda e: self.cb.on_toggle_noise())
        self.root.bind("<KeyPress-m>", lambda e: self.cb.on_test_mic())
        self.root.bind("<KeyPress-t>", lambda e: self.cb.on_test_tts())
        self.root.bind("<KeyPress-q>", lambda e: self.cb.on_quit())
        self.root.protocol("WM_DELETE_WINDOW", self.cb.on_quit)

    # ---- Layout: Floor -------------------------------------------------

    def _build_floor(self):
        self.floor_frame = tk.Frame(self.root, bg="black")

        self.font_big = tkfont.Font(family="DejaVu Sans", size=72, weight="bold")
        self.font_sub = tkfont.Font(family="DejaVu Sans", size=36, weight="normal")

        self.floor_main = tk.Label(
            self.floor_frame,
            text="",
            font=self.font_big,
            fg="#ffeb3b",
            bg="black",
            wraplength=1200,
            justify="center",
        )
        self.floor_main.pack(expand=True, fill="both", padx=40, pady=(60, 20))

        self.floor_sub = tk.Label(
            self.floor_frame,
            text="",
            font=self.font_sub,
            fg="white",
            bg="black",
            wraplength=1200,
            justify="center",
        )
        self.floor_sub.pack(side="bottom", fill="x", pady=60)

    # ---- Layout: Debug -------------------------------------------------

    def _build_debug(self):
        self.debug_frame = tk.Frame(self.root, bg="#111111")

        # Status (groot)
        self.font_status = tkfont.Font(family="DejaVu Sans", size=48, weight="bold")
        self.lbl_status = tk.Label(
            self.debug_frame, text="IDLE",
            font=self.font_status, fg=STATUS_COLORS["IDLE"], bg="#111111",
        )
        self.lbl_status.pack(pady=(20, 10))

        # VU-meter
        vu_frame = tk.Frame(self.debug_frame, bg="#111111")
        vu_frame.pack(fill="x", padx=40)
        tk.Label(vu_frame, text="Mic:", fg="white", bg="#111111",
                 font=("DejaVu Sans", 14)).pack(side="left")
        self.vu_canvas = tk.Canvas(vu_frame, height=22, bg="#222222",
                                   highlightthickness=0)
        self.vu_canvas.pack(side="left", fill="x", expand=True, padx=10)
        self.vu_bar = self.vu_canvas.create_rectangle(0, 0, 0, 22, fill="#33cc66")

        # STT live output
        tk.Label(self.debug_frame, text="Laatste STT:", fg="#888",
                 bg="#111111", font=("DejaVu Sans", 14)).pack(anchor="w", padx=40, pady=(20, 0))
        self.lbl_stt = tk.Label(
            self.debug_frame, text="—", fg="white", bg="#111111",
            font=("DejaVu Sans", 22), wraplength=1180, justify="left", anchor="w",
        )
        self.lbl_stt.pack(fill="x", padx=40)

        # Confidence + matched
        info = tk.Frame(self.debug_frame, bg="#111111")
        info.pack(fill="x", padx=40, pady=10)
        self.lbl_conf = tk.Label(info, text="conf: —", fg="#aaa",
                                 bg="#111111", font=("DejaVu Sans", 14))
        self.lbl_conf.pack(side="left", padx=(0, 20))
        self.lbl_match = tk.Label(info, text="match: —", fg="#aaa",
                                  bg="#111111", font=("DejaVu Sans", 14))
        self.lbl_match.pack(side="left")

        # Mic / Noise indicators
        ind = tk.Frame(self.debug_frame, bg="#111111")
        ind.pack(fill="x", padx=40, pady=4)
        self.lbl_mic = tk.Label(ind, text="MIC: ON", fg="#33cc66",
                                bg="#111111", font=("DejaVu Sans", 14, "bold"))
        self.lbl_mic.pack(side="left", padx=(0, 20))
        self.lbl_nc = tk.Label(ind, text="NoiseCancel: ON", fg="#33cc66",
                               bg="#111111", font=("DejaVu Sans", 14, "bold"))
        self.lbl_nc.pack(side="left")

        # Recente reacties
        tk.Label(self.debug_frame, text="Laatste reacties:", fg="#888",
                 bg="#111111", font=("DejaVu Sans", 14)).pack(anchor="w", padx=40, pady=(20, 0))
        self.lbl_recent = tk.Label(
            self.debug_frame, text="—", fg="white", bg="#111111",
            font=("DejaVu Sans", 14), wraplength=1180, justify="left", anchor="w",
        )
        self.lbl_recent.pack(fill="x", padx=40)

        # Knoppen
        btns = tk.Frame(self.debug_frame, bg="#111111")
        btns.pack(pady=20)
        tk.Button(btns, text="Test Mic (M)",  command=self.cb.on_test_mic,
                  width=18, height=2).pack(side="left", padx=8)
        tk.Button(btns, text="Test TTS (T)",  command=self.cb.on_test_tts,
                  width=18, height=2).pack(side="left", padx=8)
        tk.Button(btns, text="Toggle NC (N)", command=self.cb.on_toggle_noise,
                  width=18, height=2).pack(side="left", padx=8)
        tk.Button(btns, text="Quit (Q)",      command=self.cb.on_quit,
                  width=18, height=2).pack(side="left", padx=8)

        tk.Label(self.debug_frame,
                 text="D = floor/debug   F11 = fullscreen   Esc = window",
                 fg="#555", bg="#111111",
                 font=("DejaVu Sans", 11)).pack(side="bottom", pady=10)

    # ---- Mode switching ------------------------------------------------

    def _show_floor(self):
        self.debug_frame.pack_forget()
        self.floor_frame.pack(fill="both", expand=True)

    def _show_debug(self):
        self.floor_frame.pack_forget()
        self.debug_frame.pack(fill="both", expand=True)

    def _toggle_debug(self):
        self._debug = not self._debug
        if self._debug:
            self._show_debug()
        else:
            self._show_floor()

    def _enter_fullscreen(self):
        self._fullscreen = True
        self.root.attributes("-fullscreen", True)

    def _exit_fullscreen(self):
        self._fullscreen = False
        self.root.attributes("-fullscreen", False)

    # ---- Public API (thread-safe) -------------------------------------

    def set_status(self, status: str):
        def _do():
            self._status = status
            self.lbl_status.config(text=status,
                                   fg=STATUS_COLORS.get(status, "white"))
            # Floor: leeg scherm tijdens LISTENING / PROCESSING
            if status in ("LISTENING", "PROCESSING", "IDLE"):
                self.floor_main.config(text="")
                self.floor_sub.config(text="")
        self.root.after(0, _do)

    def set_mic_status(self, on: bool):
        def _do():
            self._mic_on = on
            self.lbl_mic.config(
                text=f"MIC: {'ON' if on else 'OFF'}",
                fg="#33cc66" if on else "#ff4444",
            )
        self.root.after(0, _do)

    def set_noise_cancel(self, on: bool):
        def _do():
            self._noise_cancel = on
            self.lbl_nc.config(
                text=f"NoiseCancel: {'ON' if on else 'OFF'}",
                fg="#33cc66" if on else "#888888",
            )
        self.root.after(0, _do)

    def update_stt(self, text: str, confidence: float):
        def _do():
            self.lbl_stt.config(text=text or "—")
            self.lbl_conf.config(text=f"conf: {confidence:.2f}")
        self.root.after(0, _do)

    def update_match(self, matched_keywords: list[str], is_fallback: bool):
        def _do():
            if is_fallback:
                self.lbl_match.config(text="match: (fallback)")
            elif matched_keywords:
                self.lbl_match.config(text=f"match: {', '.join(matched_keywords)}")
            else:
                self.lbl_match.config(text="match: —")
        self.root.after(0, _do)

    def show_reaction(self, reaction: str, reaction_short: str):
        def _do():
            self.floor_main.config(text=reaction)
            self.floor_sub.config(text=reaction_short or "")
            ts = time.strftime("%H:%M:%S")
            self._recent.appendleft(f"[{ts}] {reaction_short or reaction[:60]}")
            self.lbl_recent.config(text="\n".join(self._recent) or "—")
        self.root.after(0, _do)

    def show_error(self, msg: str):
        def _do():
            self.lbl_status.config(text="ERROR", fg=STATUS_COLORS["ERROR"])
            self.floor_main.config(text="⚠ " + msg, fg="#ff4444")
            self.floor_sub.config(text="")
        self.root.after(0, _do)
        log.error("UI error: %s", msg)

    def update_level(self, level: float):
        # Wordt vaak aangeroepen; gebruik after_idle om mainloop niet te verstoppen.
        def _do():
            self._level = level
            try:
                w = self.vu_canvas.winfo_width()
                bar_w = max(0, min(w, int(level * w * 3)))  # *3 voor zichtbaarheid
                self.vu_canvas.coords(self.vu_bar, 0, 0, bar_w, 22)
                # kleur op basis van level
                color = "#33cc66" if level < 0.2 else "#ffaa00" if level < 0.4 else "#ff4444"
                self.vu_canvas.itemconfig(self.vu_bar, fill=color)
            except Exception:
                pass
        try:
            self.root.after_idle(_do)
        except Exception:
            pass

    # ---- Run -----------------------------------------------------------

    def run(self):
        self.root.mainloop()

    def destroy(self):
        try:
            self.root.destroy()
        except Exception:
            pass
