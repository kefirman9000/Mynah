"""Mynah - simple voice cloning desktop app (modern window).

Drag audio files anywhere onto the window to make a voice, drag a .txt file to load text.
If this window can't start, launch.py falls back to mynah_classic.py.
"""

import json
import queue
import re
import shutil
import sys
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np

import audiofx
import updater
import voiceserver
from engine import (AUDIO_TYPES, DEFAULT_ENGINE, ENGINES, OUTPUT_DIR, SOUND_TAGS, STYLES, TEMP_DIR, Engine,
                    convert_audio, load_pronunciations, qwen_installed, save_pronunciations)
from mynah_classic import READ_ALOUD, REC_MAX, REC_SR, open_folder, play_wav, stop_audio

try:  # drag & drop is optional - the app works without it
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:  # noqa: BLE001
    TkinterDnD = None
    DND_FILES = None

TEXT_TYPES = (".txt", ".md", ".srt", ".text")

# ---------------------------------------------------------------- colours (light, dark)
BG = ("#eef1f6", "#12141a")
CARD = ("#ffffff", "#1b1e27")
CARD_BORDER = ("#e3e7ee", "#272b36")
TEXT = ("#111827", "#eef0f4")
MUTED = ("#6b7280", "#9aa3b2")
ACCENT = ("#2563eb", "#3b82f6")
ACCENT_HOVER = ("#1d4ed8", "#2563eb")
GREEN = ("#16a34a", "#22c55e")
GREEN_HOVER = ("#15803d", "#16a34a")
RED = ("#dc2626", "#ef4444")
RED_HOVER = ("#b91c1c", "#dc2626")
SOFT = ("#eef2f7", "#252a36")
SOFT_HOVER = ("#e2e8f0", "#2f3544")
DROP_BG = ("#eff6ff", "#162033")
DROP_BORDER = ("#93c5fd", "#3b5b9a")
DROP_ACTIVE = ("#dbeafe", "#1d3a6b")
WARN_BG = ("#fef3c7", "#3a2f12")
WARN_TEXT = ("#92400e", "#fcd34d")
OK_TEXT = ("#15803d", "#4ade80")
ERR_TEXT = ("#b91c1c", "#f87171")
ROW_BG = ("#f8fafc", "#222633")
ROW_ACTIVE = ("#dbeafe", "#1e3a8a")


def split_drop(widget, data):
    """tkdnd gives '{C:/a b.wav} C:/c.wav' - turn it into a list of paths."""
    try:
        return [p for p in widget.tk.splitlist(data) if p]
    except Exception:  # noqa: BLE001
        return [p for p in re.findall(r"\{([^}]*)\}|(\S+)", data) for p in p if p]


SETTINGS_FILE = updater.APP_DIR / "settings.json"


def load_settings():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(**changes):
    data = load_settings()
    data.update(changes)
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------- small dialogs
class AskDialog(ctk.CTkToplevel):
    """Simple modern 'type something' dialog with a prefilled value."""

    def __init__(self, parent, title, message, value="", multiline=False):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.result = None
        self.configure(fg_color=CARD)
        f = parent.fonts
        ctk.CTkLabel(self, text=message, font=f["body"], text_color=TEXT, justify="left",
                     anchor="w", wraplength=440).pack(fill="x", padx=22, pady=(20, 10))
        if multiline:
            self.box = ctk.CTkTextbox(self, width=460, height=120, font=f["text"], wrap="word")
            self.box.insert("1.0", value)
        else:
            self.box = ctk.CTkEntry(self, width=460, height=38, font=f["text"])
            self.box.insert(0, value)
            self.box.bind("<Return>", lambda e: self.ok())
        self.box.pack(padx=22)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=22, pady=18)
        ctk.CTkButton(row, text="OK", width=110, height=36, font=f["button"], command=self.ok,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER).pack(side="right")
        ctk.CTkButton(row, text="Cancel", width=90, height=36, font=f["body"], command=self.destroy,
                      fg_color=SOFT, hover_color=SOFT_HOVER, text_color=TEXT).pack(side="right", padx=8)
        self.bind("<Escape>", lambda e: self.destroy())
        self.transient(parent)
        self.after(150, self._focus)

    def _focus(self):
        try:
            self.grab_set()
            self.box.focus_set()
            self.lift()
        except tk.TclError:
            pass

    def ok(self):
        if isinstance(self.box, ctk.CTkTextbox):
            self.result = self.box.get("1.0", "end").strip()
        else:
            self.result = self.box.get().strip()
        self.destroy()

    @classmethod
    def ask(cls, parent, title, message, value="", multiline=False):
        d = cls(parent, title, message, value, multiline)
        parent.wait_window(d)
        return d.result


class RecordDialog(ctk.CTkToplevel):
    """Read the text out loud: Start -> Stop -> Listen -> Use this."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Record a voice")
        self.resizable(False, False)
        self.configure(fg_color=CARD)
        self.result = None
        self.stream = None
        self.frames = []
        self.level = 0.0
        self.recorded = None
        f = parent.fonts

        ctk.CTkLabel(self, text="🎤  Record a voice", font=f["h2"], text_color=TEXT,
                     anchor="w").pack(fill="x", padx=24, pady=(20, 2))
        ctk.CTkLabel(self, text="Press Start, then read this out loud in your normal voice (about 15 seconds). "
                                "A quiet room works best.", font=f["small"], text_color=MUTED,
                     wraplength=520, justify="left", anchor="w").pack(fill="x", padx=24)
        box = ctk.CTkFrame(self, fg_color=DROP_BG, corner_radius=12)
        box.pack(fill="x", padx=24, pady=14)
        ctk.CTkLabel(box, text=READ_ALOUD, font=f["read"], text_color=TEXT, wraplength=500,
                     justify="left", anchor="w").pack(fill="x", padx=16, pady=14)

        self.timer = ctk.CTkLabel(self, text="0.0 s", font=f["h1"], text_color=TEXT)
        self.timer.pack()
        self.meter = ctk.CTkProgressBar(self, width=480, height=10, progress_color=GREEN)
        self.meter.set(0)
        self.meter.pack(pady=(6, 2))
        self.hint = ctk.CTkLabel(self, text="Mic level — it should bounce while you talk", font=f["small"],
                                 text_color=MUTED)
        self.hint.pack()

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=18)
        self.rec_btn = ctk.CTkButton(row, text="●  Start recording", width=170, height=40, font=f["button"],
                                     fg_color=RED, hover_color=RED_HOVER, command=self.toggle)
        self.rec_btn.pack(side="left", padx=4)
        self.listen_btn = ctk.CTkButton(row, text="▶  Listen", width=100, height=40, font=f["body"],
                                        fg_color=SOFT, hover_color=SOFT_HOVER, text_color=TEXT,
                                        command=self.listen, state="disabled")
        self.listen_btn.pack(side="left", padx=4)
        self.use_btn = ctk.CTkButton(row, text="✓  Use this", width=120, height=40, font=f["button"],
                                     fg_color=GREEN, hover_color=GREEN_HOVER, command=self.use,
                                     state="disabled")
        self.use_btn.pack(side="left", padx=4)
        ctk.CTkButton(row, text="Cancel", width=80, height=40, font=f["body"], fg_color="transparent",
                      hover_color=SOFT_HOVER, text_color=MUTED, command=self.cancel).pack(side="left", padx=4)

        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.transient(parent)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.lift()
        except tk.TclError:
            pass

    def _callback(self, indata, frames, time_info, status):  # audio thread
        self.frames.append(indata.copy())
        self.level = float(np.abs(indata).max()) if len(indata) else 0.0

    def toggle(self):
        if self.stream is None:
            self.start()
        else:
            self.stop()

    def start(self):
        try:
            import sounddevice as sd
            stop_audio()
            self.frames = []
            self.stream = sd.InputStream(samplerate=REC_SR, channels=1, dtype="float32", callback=self._callback)
            self.stream.start()
        except Exception as e:  # noqa: BLE001
            self.stream = None
            messagebox.showerror("Microphone", "Couldn't use your microphone.\n\nCheck it's plugged in and that "
                                 "Windows lets apps use the mic (Settings > Privacy > Microphone).\n\n"
                                 f"{e}", parent=self)
            return
        self.rec_btn.configure(text="■  Stop", fg_color=("#374151", "#4b5563"), hover_color=("#1f2937", "#374151"))
        self.listen_btn.configure(state="disabled")
        self.use_btn.configure(state="disabled")
        self._tick()

    def _tick(self):
        if self.stream is None:
            return
        secs = sum(len(f) for f in self.frames) / REC_SR
        self.timer.configure(text=f"{secs:.1f} s", text_color=OK_TEXT if secs >= 10 else TEXT)
        self.meter.set(min(self.level * 2.5, 1.0))
        if secs >= REC_MAX:
            self.stop()
            return
        self.after(100, self._tick)

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass
            self.stream = None
        self.rec_btn.configure(text="●  Record again", fg_color=RED, hover_color=RED_HOVER)
        self.meter.set(0)
        if not self.frames:
            return
        import soundfile as sf
        data = np.concatenate(self.frames)[:, 0]
        self.recorded = TEMP_DIR / "recording.wav"
        sf.write(self.recorded, data, REC_SR)
        secs = len(data) / REC_SR
        self.listen_btn.configure(state="normal")
        self.use_btn.configure(state="normal")
        if float(np.abs(data).max()) < 0.02:
            self.hint.configure(text="⚠ That was almost silent — is the right mic selected in Windows?",
                                text_color=WARN_TEXT)
        elif secs < 6:
            self.hint.configure(text="⚠ A bit short — 10–20 seconds sounds better. You can record again.",
                                text_color=WARN_TEXT)
        else:
            self.hint.configure(text="👍 Sounds good! Click Listen to check, then Use this.", text_color=OK_TEXT)

    def listen(self):
        if self.recorded:
            play_wav(self.recorded)

    def use(self):
        self.result = self.recorded
        self.destroy()

    def cancel(self):
        if self.stream is not None:
            self.stop()
        self.result = None
        self.destroy()


class MergeDialog(ctk.CTkToplevel):
    """Pick 2+ voices, set how much of each, preview, save as a new voice."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Merge voices")
        self.geometry("560x640")
        self.resizable(False, True)
        self.configure(fg_color=CARD)
        f = app.fonts
        ctk.CTkLabel(self, text="🧬  Merge voices", font=f["h2"], text_color=TEXT,
                     anchor="w").pack(fill="x", padx=22, pady=(18, 2))
        ctk.CTkLabel(self, text="Tick two or more voices and slide to set how much of each you want. "
                                "Similar voices blend best. The strongest voice also sets the rhythm.",
                     font=f["small"], text_color=MUTED, wraplength=500, justify="left",
                     anchor="w").pack(fill="x", padx=22)

        self.rows = {}
        box = ctk.CTkScrollableFrame(self, fg_color=SOFT, corner_radius=12, height=230)
        box.pack(fill="both", expand=True, padx=22, pady=12)
        voices = [v for v in Engine.list_voices() if not app.engine.is_merged(v)]
        if len(voices) < 2:
            ctk.CTkLabel(box, text="You need at least two (non-merged) voices first.", font=f["body"],
                         text_color=MUTED).pack(pady=30)
        for v in voices:
            row = ctk.CTkFrame(box, fg_color=ROW_BG, corner_radius=10)
            row.pack(fill="x", padx=4, pady=3)
            on = tk.BooleanVar(value=False)
            weight = tk.DoubleVar(value=50)
            pct = ctk.CTkLabel(row, text="", width=48, font=f["small"], text_color=MUTED)
            ctk.CTkCheckBox(row, text=v, variable=on, width=150, font=f["body"], text_color=TEXT,
                            command=self.update_pcts).pack(side="left", padx=10, pady=8)
            ctk.CTkSlider(row, from_=0, to=100, number_of_steps=20, variable=weight, width=220,
                          command=lambda _v: self.update_pcts()).pack(side="left", padx=6)
            pct.pack(side="left", padx=6)
            self.rows[v] = (on, weight, pct)

        form = ctk.CTkFrame(self, fg_color="transparent")
        form.pack(fill="x", padx=22)
        ctk.CTkLabel(form, text="Test sentence", font=f["small"], text_color=MUTED, anchor="w").pack(fill="x")
        self.test = ctk.CTkEntry(form, height=34, font=f["body"])
        self.test.insert(0, "Hi there! This is what our merged voice sounds like.")
        self.test.pack(fill="x", pady=(2, 8))
        ctk.CTkLabel(form, text="Name for the new voice", font=f["small"], text_color=MUTED, anchor="w").pack(fill="x")
        self.name = ctk.CTkEntry(form, height=34, font=f["body"], placeholder_text="e.g. Mix One")
        self.name.pack(fill="x", pady=(2, 0))
        self.status = ctk.CTkLabel(self, text="", font=f["small"], text_color=MUTED, wraplength=500,
                                   justify="left", anchor="w")
        self.status.pack(fill="x", padx=22, pady=(8, 0))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=16)
        self.preview_btn = ctk.CTkButton(btns, text="▶  Preview", width=120, height=38, font=f["button"],
                                         fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self.preview)
        self.preview_btn.pack(side="left")
        ctk.CTkButton(btns, text="💾  Save voice", width=130, height=38, font=f["button"], fg_color=GREEN,
                      hover_color=GREEN_HOVER, command=self.save).pack(side="left", padx=8)
        ctk.CTkButton(btns, text="Close", width=80, height=38, font=f["body"], fg_color="transparent",
                      hover_color=SOFT_HOVER, text_color=MUTED, command=self.destroy).pack(side="right")
        self.update_pcts()
        self.transient(app)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.lift()
        except tk.TclError:
            pass

    def parts(self):
        return [{"voice": v, "weight": float(w.get())} for v, (on, w, _) in self.rows.items()
                if on.get() and float(w.get()) > 0]

    def update_pcts(self):
        parts = self.parts()
        total = sum(p["weight"] for p in parts) or 1
        chosen = {p["voice"]: p["weight"] for p in parts}
        for v, (_, _, lbl) in self.rows.items():
            lbl.configure(text=f"{round(chosen[v] / total * 100)}%" if v in chosen else "")

    def set_status(self, msg, color=MUTED):
        self.status.configure(text=msg, text_color=color)

    def preview(self):
        parts = self.parts()
        if len(parts) < 2:
            self.set_status("Tick at least two voices.", WARN_TEXT)
            return
        if self.app.busy:
            self.set_status("Mynah is busy — try again in a moment.", WARN_TEXT)
            return
        self.preview_btn.configure(state="disabled", text="Making…")
        self.set_status("Making a preview…")
        self.app.preview_merge(parts, self.test.get().strip() or "Hello there!", self)

    def preview_done(self, ok, msg):
        try:
            self.preview_btn.configure(state="normal", text="▶  Preview")
            self.set_status(msg, OK_TEXT if ok else ERR_TEXT)
        except tk.TclError:
            pass  # dialog was closed

    def save(self):
        try:
            name, mix = self.app.engine.save_merged_voice(self.name.get(), self.parts())
        except ValueError as e:
            self.set_status(str(e), ERR_TEXT)
            return
        self.app.refresh_voices(select=name)
        self.app.set_status(f"🧬 Saved merged voice “{name}” ({mix}).", OK_TEXT)
        self.destroy()


class PronunciationDialog(ctk.CTkToplevel):
    """Words the voice says wrong -> how to say them. Applied everywhere automatically."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Pronunciations")
        self.geometry("620x600")
        self.configure(fg_color=CARD)
        f = app.fonts
        ctk.CTkLabel(self, text="🗣  Pronunciations", font=f["h2"], text_color=TEXT,
                     anchor="w").pack(fill="x", padx=22, pady=(18, 2))
        ctk.CTkLabel(self, text="If a word comes out wrong, write it the way it sounds. "
                                "Example: kefirman → keh-feer-man, GIF → jif. Applies to every voice and engine. "
                                "Use ▶ to test.", font=f["small"], text_color=MUTED, wraplength=560,
                     justify="left", anchor="w").pack(fill="x", padx=22)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=30, pady=(12, 0))
        ctk.CTkLabel(head, text="Word", width=200, anchor="w", font=f["small"], text_color=MUTED).pack(side="left")
        ctk.CTkLabel(head, text="Say it like", width=200, anchor="w", font=f["small"],
                     text_color=MUTED).pack(side="left", padx=28)
        self.box = ctk.CTkScrollableFrame(self, fg_color=SOFT, corner_radius=12)
        self.box.pack(fill="both", expand=True, padx=22, pady=6)
        self.rows = []
        for d in load_pronunciations():
            self.add_row(d["word"], d["say"])
        if not self.rows:
            self.add_row()
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=22, pady=16)
        ctk.CTkButton(btns, text="＋  Add word", width=120, height=38, font=f["body"], fg_color=SOFT,
                      hover_color=SOFT_HOVER, text_color=TEXT, command=self.add_row).pack(side="left")
        ctk.CTkButton(btns, text="💾  Save", width=110, height=38, font=f["button"], fg_color=GREEN,
                      hover_color=GREEN_HOVER, command=self.save).pack(side="right")
        ctk.CTkButton(btns, text="Cancel", width=80, height=38, font=f["body"], fg_color="transparent",
                      hover_color=SOFT_HOVER, text_color=MUTED, command=self.destroy).pack(side="right", padx=8)
        self.transient(app)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.lift()
        except tk.TclError:
            pass

    def add_row(self, word="", say=""):
        f = self.app.fonts
        row = ctk.CTkFrame(self.box, fg_color="transparent")
        row.pack(fill="x", pady=3)
        w = ctk.CTkEntry(row, width=200, height=32, font=f["body"], placeholder_text="word")
        w.insert(0, word)
        w.pack(side="left", padx=(4, 6))
        ctk.CTkLabel(row, text="→", font=f["body"], text_color=MUTED).pack(side="left")
        s_ = ctk.CTkEntry(row, width=200, height=32, font=f["body"], placeholder_text="say it like")
        s_.insert(0, say)
        s_.pack(side="left", padx=6)
        ctk.CTkButton(row, text="▶", width=34, height=32, font=f["button"], fg_color=SOFT, hover_color=SOFT_HOVER,
                      text_color=TEXT, command=lambda: self.app.say_test(s_.get() or w.get())).pack(side="left")
        entry = (row, w, s_)
        ctk.CTkButton(row, text="✕", width=34, height=32, font=f["button"], fg_color="transparent",
                      hover_color=SOFT_HOVER, text_color=MUTED,
                      command=lambda: self.remove_row(entry)).pack(side="left", padx=4)
        self.rows.append(entry)

    def remove_row(self, entry):
        entry[0].destroy()
        self.rows.remove(entry)

    def save(self):
        items = save_pronunciations([{"word": w.get(), "say": s_.get()} for _, w, s_ in self.rows])
        self.app.set_status(f"🗣 Saved {len(items)} pronunciation{'s' if len(items) != 1 else ''}. "
                            "They're used from now on.", OK_TEXT)
        self.destroy()


# ---------------------------------------------------------------- main window
_BASE = (ctk.CTk, TkinterDnD.DnDWrapper) if TkinterDnD else (ctk.CTk,)


class MainWindow(*_BASE):
    def __init__(self):
        super().__init__()
        self.dnd = False
        if TkinterDnD:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self.dnd = True
            except Exception as e:  # noqa: BLE001
                print(f"[dnd] drag & drop unavailable: {e}")

        self.engine = Engine()
        self.events = queue.Queue()
        self.busy = False
        self.stop_flag = False
        self.take = None
        self.last_output = None
        self.last_name = "speech"
        self.update_info = None
        self._last_drop = (0.0, "")
        self.line_rows = []

        self.settings = load_settings()
        self.engine_name = self.settings.get("engine", DEFAULT_ENGINE)
        if self.engine_name not in ENGINES or (self.engine_name == "Qwen3-TTS" and not qwen_installed()):
            self.engine_name = DEFAULT_ENGINE
        self.title(f"Mynah  v{updater.local_version()}")
        self.geometry("1220x820")
        self.minsize(1060, 720)
        self.configure(fg_color=BG)

        fam = "Segoe UI" if sys.platform.startswith("win") else "Helvetica"
        self.fonts = {
            "title": ctk.CTkFont(family=fam, size=26, weight="bold"),
            "h1": ctk.CTkFont(family=fam, size=22, weight="bold"),
            "h2": ctk.CTkFont(family=fam, size=16, weight="bold"),
            "body": ctk.CTkFont(family=fam, size=13),
            "small": ctk.CTkFont(family=fam, size=12),
            "button": ctk.CTkFont(family=fam, size=13, weight="bold"),
            "speak": ctk.CTkFont(family=fam, size=20, weight="bold"),
            "text": ctk.CTkFont(family=fam, size=14),
            "read": ctk.CTkFont(family=fam, size=15),
            "line": ctk.CTkFont(family=fam, size=12),
        }

        self._build_header()
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(6, 16))
        body.grid_columnconfigure(0, weight=3, uniform="col")
        body.grid_columnconfigure(1, weight=2, uniform="col")
        body.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ctk.CTkFrame(body, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        self._build_voice(left)
        self._build_text(left)
        self._build_speak(left)
        self._build_sound(right)
        self._build_lines(right)
        self._setup_dnd()

        self.refresh_voices()
        self.set_busy(True, "Starting the voice engine… The very first time it downloads a few GB — "
                            "just leave it open.")
        self.progress.configure(mode="indeterminate")
        self.progress.start()
        # Let other apps on this PC (like the Local AI Coding Manager) use these voices.
        self.voice_server = voiceserver.VoiceServer(
            self.engine, updater.local_version(),
            on_request=lambda who, what: self.events.put(("server_request", (who, what))))
        self.server_on = False
        self.run_bg(self._start_server_and_engine)
        self.after(100, self.poll)
        self.after(1500, self.check_updates)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ============================================================ layout helpers
    def card(self, parent, icon, title, hint=None, expand=False):
        outer = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=16, border_width=1, border_color=CARD_BORDER)
        outer.pack(fill="both" if expand else "x", expand=expand, pady=6)
        head = ctk.CTkFrame(outer, fg_color="transparent")
        head.pack(fill="x", padx=18, pady=(14, 0))
        badge = ctk.CTkLabel(head, text=icon, width=30, height=30, corner_radius=15, fg_color=ACCENT,
                             text_color="white", font=self.fonts["button"])
        badge.pack(side="left")
        ctk.CTkLabel(head, text=title, font=self.fonts["h2"], text_color=TEXT).pack(side="left", padx=10)
        if hint:
            ctk.CTkLabel(outer, text=hint, font=self.fonts["small"], text_color=MUTED, justify="left",
                         anchor="w", wraplength=560).pack(fill="x", padx=18, pady=(4, 0))
        body = ctk.CTkFrame(outer, fg_color="transparent")
        body.pack(fill="both", expand=expand, padx=18, pady=(10, 16))
        return body

    def soft_button(self, parent, text, command, width=110, **kw):
        return ctk.CTkButton(parent, text=text, command=command, width=width, height=34,
                             font=self.fonts["body"], fg_color=SOFT, hover_color=SOFT_HOVER,
                             text_color=TEXT, corner_radius=10, **kw)

    def main_button(self, parent, text, command, color=ACCENT, hover=ACCENT_HOVER, height=36, width=140, font=None):
        return ctk.CTkButton(parent, text=text, command=command, height=height, width=width,
                             font=font or self.fonts["button"], fg_color=color, hover_color=hover,
                             text_color="white", corner_radius=10)

    # ============================================================ header
    def _build_header(self):
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(16, 0))
        ctk.CTkLabel(top, text="🐦  Mynah", font=self.fonts["title"], text_color=TEXT).pack(side="left")
        ctk.CTkLabel(top, text="   Make any voice say anything — everything stays on your PC.",
                     font=self.fonts["body"], text_color=MUTED).pack(side="left", pady=(6, 0))
        theme = self.settings.get("theme", "System")
        self.theme_var = tk.StringVar(value=theme if theme in ("Light", "Dark", "System") else "System")
        ctk.set_appearance_mode(self.theme_var.get().lower())
        ctk.CTkSegmentedButton(top, values=["Light", "Dark", "System"], variable=self.theme_var,
                               command=self.set_theme,
                               font=self.fonts["small"]).pack(side="right")
        self.check_btn = ctk.CTkButton(top, text="Check for updates", width=140, height=30, fg_color="transparent",
                                       hover_color=SOFT_HOVER, text_color=ACCENT, font=self.fonts["small"],
                                       command=lambda: self.check_updates(manual=True))
        self.check_btn.pack(side="right", padx=10)

        self.header_anchor = top
        self.update_bar = ctk.CTkFrame(self, fg_color=WARN_BG, corner_radius=12)
        self.update_label = ctk.CTkLabel(self.update_bar, text="", font=self.fonts["body"], text_color=WARN_TEXT)
        self.update_label.pack(side="left", padx=16, pady=10)
        self.update_btn = self.main_button(self.update_bar, "⬇  Update now", self.do_update,
                                           color=("#d97706", "#b45309"), hover=("#b45309", "#92400e"), height=32)
        self.update_btn.pack(side="right", padx=12, pady=8)

    # ============================================================ 1. voice
    def _build_voice(self, parent):
        b = self.card(parent, "1", "Choose a voice")
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x")
        self.voice_var = tk.StringVar()
        self.voice_menu = ctk.CTkOptionMenu(row, variable=self.voice_var, values=["(no voices yet)"], width=220,
                                            height=36, font=self.fonts["body"], dropdown_font=self.fonts["body"],
                                            fg_color=SOFT, button_color=SOFT_HOVER, button_hover_color=DROP_BORDER,
                                            text_color=TEXT, dynamic_resizing=False)
        self.voice_menu.pack(side="left")
        self.soft_button(row, "▶  Hear it", self.hear_voice, width=100).pack(side="left", padx=8)
        self.soft_button(row, "🧬  Merge", self.open_merge, width=100).pack(side="left")
        self.soft_button(row, "📝", self.edit_transcript, width=40).pack(side="left", padx=8)
        self.soft_button(row, "🗑", self.delete_voice, width=40).pack(side="left")

        self.drop_zone = ctk.CTkFrame(b, fg_color=DROP_BG, border_color=DROP_BORDER, border_width=2,
                                      corner_radius=14)
        self.drop_zone.pack(fill="x", pady=(12, 0))
        self.drop_title = ctk.CTkLabel(self.drop_zone, text="🎵  Drop audio files here to make a new voice",
                                       font=self.fonts["h2"], text_color=TEXT)
        self.drop_title.pack(pady=(14, 2))
        self.drop_sub = ctk.CTkLabel(self.drop_zone, text="One person talking · 10–20 seconds is perfect · "
                                                          "long videos or podcasts are fine too",
                                     font=self.fonts["small"], text_color=MUTED)
        self.drop_sub.pack()
        btns = ctk.CTkFrame(self.drop_zone, fg_color="transparent")
        btns.pack(pady=(10, 14))
        self.rec_btn = self.main_button(btns, "🎤  Record", self.record_voice, color=GREEN, hover=GREEN_HOVER,
                                        width=130)
        self.rec_btn.pack(side="left", padx=5)
        self.files_btn = self.main_button(btns, "📁  Browse files", self.new_voice, width=150)
        self.files_btn.pack(side="left", padx=5)
        if not self.dnd:
            self.drop_title.configure(text="🎵  Make a new voice")

        self.clean_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(b, text="🧹  Clean up background noise (recommended)", variable=self.clean_var,
                        font=self.fonts["body"], text_color=TEXT).pack(anchor="w", pady=(10, 0))

    # ============================================================ 2. text
    def _build_text(self, parent):
        hint = "Any length. For a conversation start lines with a name in brackets: [Mike] Hi there!"
        if self.dnd:
            hint += "  You can also drop a .txt file here."
        b = self.card(parent, "2", "What should it say?", hint)
        self.text = ctk.CTkTextbox(b, height=150, font=self.fonts["text"], wrap="word", corner_radius=10,
                                   border_width=1, border_color=CARD_BORDER)
        self.text.pack(fill="x")
        self.text.insert("1.0", "Hello! This is my cloned voice. Pretty cool, right?")
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(row, text="Style", font=self.fonts["body"], text_color=MUTED).pack(side="left")
        self.style_var = tk.StringVar(value="Normal")
        ctk.CTkSegmentedButton(row, values=list(STYLES), variable=self.style_var,
                               font=self.fonts["small"]).pack(side="left", padx=10)
        row2 = ctk.CTkFrame(b, fg_color="transparent")
        row2.pack(fill="x", pady=(8, 0))
        self.sound_menu = ctk.CTkOptionMenu(row2, values=["😄  Add sound…"] + [f"[{t}]" for t in SOUND_TAGS],
                                            command=self.insert_sound, width=150, height=34,
                                            font=self.fonts["body"], dropdown_font=self.fonts["body"],
                                            fg_color=SOFT, button_color=SOFT_HOVER, button_hover_color=DROP_BORDER,
                                            text_color=TEXT, dynamic_resizing=False)
        self.sound_menu.pack(side="left")
        self.soft_button(row2, "👥  Add speaker", self.add_speaker, width=130).pack(side="left", padx=8)
        self.soft_button(row2, "🗣  Pronunciations", self.open_pronunciations, width=150).pack(side="left")

    # ============================================================ 3. speak
    def _build_speak(self, parent):
        b = self.card(parent, "3", "Speak")
        erow = ctk.CTkFrame(b, fg_color="transparent")
        erow.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(erow, text="Engine", font=self.fonts["body"], text_color=MUTED).pack(side="left")
        self.engine_var = tk.StringVar(value=self.engine_name)
        self.engine_menu = ctk.CTkOptionMenu(erow, variable=self.engine_var, values=list(ENGINES),
                                             command=self.choose_engine, width=180, height=32,
                                             font=self.fonts["body"], dropdown_font=self.fonts["body"],
                                             dynamic_resizing=False)
        self.engine_menu.pack(side="left", padx=10)
        self.engine_desc = ctk.CTkLabel(erow, text=ENGINES[self.engine_name], font=self.fonts["small"],
                                        text_color=MUTED, anchor="w", justify="left", wraplength=380)
        self.engine_desc.pack(side="left", fill="x", expand=True)
        self.speak_btn = ctk.CTkButton(b, text="🔊   SPEAK", height=56, corner_radius=14, font=self.fonts["speak"],
                                       fg_color=ACCENT, hover_color=ACCENT_HOVER, command=self.speak)
        self.speak_btn.pack(fill="x")
        self.progress = ctk.CTkProgressBar(b, height=8, progress_color=GREEN, mode="determinate")
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(12, 6))
        self.status = ctk.CTkLabel(b, text="", font=self.fonts["body"], text_color=MUTED, anchor="w",
                                   justify="left", wraplength=620)
        self.status.pack(fill="x")
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        self.soft_button(row, "▶  Play", self.play_last, width=80).pack(side="left")
        self.soft_button(row, "■  Stop", stop_audio, width=80).pack(side="left", padx=6)
        self.soft_button(row, "💾  Save as…", self.save_as, width=110).pack(side="left")
        self.soft_button(row, "📂  Folder", lambda: open_folder(OUTPUT_DIR), width=100).pack(side="left", padx=6)
        self.fmt_var = tk.StringVar(value="MP3")
        ctk.CTkSegmentedButton(row, values=["MP3", "WAV"], variable=self.fmt_var,
                               font=self.fonts["small"]).pack(side="right")
        self.subs_var = tk.BooleanVar(value=bool(self.settings.get("subtitles", False)))
        ctk.CTkCheckBox(row, text="📝 Subtitles", variable=self.subs_var, width=110, font=self.fonts["small"],
                        text_color=TEXT, command=lambda: save_settings(subtitles=bool(self.subs_var.get()))
                        ).pack(side="right", padx=10)

    # ============================================================ sound
    def _build_sound(self, parent):
        b = self.card(parent, "♪", "Sound", "Change these any time, then “Apply to last result”.")
        g = ctk.CTkFrame(b, fg_color="transparent")
        g.pack(fill="x")
        g.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(g, text="Effect", font=self.fonts["body"], text_color=TEXT).grid(row=0, column=0, sticky="w")
        self.preset_var = tk.StringVar(value="Natural")
        ctk.CTkOptionMenu(g, variable=self.preset_var, values=audiofx.PRESETS, height=32,
                          font=self.fonts["body"], dropdown_font=self.fonts["body"], fg_color=SOFT,
                          button_color=SOFT_HOVER, button_hover_color=DROP_BORDER, text_color=TEXT
                          ).grid(row=0, column=1, columnspan=2, sticky="ew", padx=(12, 0), pady=4)

        self.speed_var = tk.DoubleVar(value=1.0)
        self.pitch_var = tk.DoubleVar(value=0.0)
        self.speed_lbl = ctk.CTkLabel(g, text="1.00×", width=56, font=self.fonts["small"], text_color=MUTED)
        self.pitch_lbl = ctk.CTkLabel(g, text="0", width=56, font=self.fonts["small"], text_color=MUTED)
        ctk.CTkLabel(g, text="Speed", font=self.fonts["body"], text_color=TEXT).grid(row=1, column=0, sticky="w")
        ctk.CTkSlider(g, from_=0.75, to=1.25, number_of_steps=10, variable=self.speed_var,
                      command=lambda v: self.speed_lbl.configure(text=f"{float(v):.2f}×")
                      ).grid(row=1, column=1, sticky="ew", padx=(12, 6), pady=8)
        self.speed_lbl.grid(row=1, column=2)
        ctk.CTkLabel(g, text="Pitch", font=self.fonts["body"], text_color=TEXT).grid(row=2, column=0, sticky="w")
        ctk.CTkSlider(g, from_=-6, to=6, number_of_steps=24, variable=self.pitch_var,
                      command=lambda v: self.pitch_lbl.configure(text=f"{float(v):+.1f}".replace("+0.0", "0"))
                      ).grid(row=2, column=1, sticky="ew", padx=(12, 6), pady=8)
        self.pitch_lbl.grid(row=2, column=2)

        self.enh_var = tk.BooleanVar(value=False)
        kind = "AI" if audiofx.ai_enhance_available() else "built-in"
        ctk.CTkSwitch(b, text=f"✨  Enhance — clearer, fuller sound ({kind})", variable=self.enh_var,
                      onvalue=True, offvalue=False, font=self.fonts["body"], text_color=TEXT,
                      progress_color=GREEN).pack(anchor="w", pady=(8, 4))
        self.loud_var = tk.BooleanVar(value=True)
        ctk.CTkSwitch(b, text="📺  YouTube loudness — even, never distorted", variable=self.loud_var,
                      onvalue=True, offvalue=False, font=self.fonts["body"], text_color=TEXT,
                      progress_color=GREEN).pack(anchor="w", pady=4)
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        self.main_button(row, "🔄  Apply to last result", self.apply_fx, width=200).pack(side="left")
        self.soft_button(row, "Reset", self.reset_fx, width=70).pack(side="left", padx=8)

    # ============================================================ lines
    def _build_lines(self, parent):
        b = self.card(parent, "✎", "Fix a line",
                      "Something sound off? ▶ hear the line, ↻ redo it (every try is a bit different), "
                      "or ✎ change the words.", expand=True)
        self.lines_frame = ctk.CTkScrollableFrame(b, fg_color=SOFT, corner_radius=12)
        self.lines_frame.pack(fill="both", expand=True)
        self.lines_empty = ctk.CTkLabel(self.lines_frame, text="Your lines show up here after you press SPEAK.",
                                        font=self.fonts["small"], text_color=MUTED)
        self.lines_empty.pack(pady=30)

    # ============================================================ drag & drop
    def _setup_dnd(self):
        if not self.dnd:
            return
        targets = [self, self.drop_zone, self.drop_title, self.drop_sub, self.text]
        inner = getattr(self.text, "_textbox", None)
        if inner is not None:
            targets.append(inner)
        for w in targets:
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self.on_drop)
                w.dnd_bind("<<DropEnter>>", self.on_drag_enter)
                w.dnd_bind("<<DropLeave>>", self.on_drag_leave)
            except Exception as e:  # noqa: BLE001
                print(f"[dnd] couldn't register {w}: {e}")

    def on_drag_enter(self, event):
        self.drop_zone.configure(fg_color=DROP_ACTIVE, border_color=ACCENT)
        self.drop_title.configure(text="📥  Let go to use these files")
        return event.action

    def on_drag_leave(self, event):
        self.drop_zone.configure(fg_color=DROP_BG, border_color=DROP_BORDER)
        self.drop_title.configure(text="🎵  Drop audio files here to make a new voice")
        return event.action

    def on_drop(self, event):
        self.on_drag_leave(event)
        now = time.time()
        if event.data == self._last_drop[1] and now - self._last_drop[0] < 1.0:
            return event.action  # same drop reported by a parent widget too
        self._last_drop = (now, event.data)
        paths = [Path(p) for p in split_drop(self, event.data)]
        audio = [str(p) for p in paths if p.suffix.lower() in AUDIO_TYPES]
        texts = [p for p in paths if p.suffix.lower() in TEXT_TYPES]
        if audio:
            if self.busy:
                messagebox.showinfo("Mynah", "Wait until it's finished, then drop the files again.")
            else:
                self.after(50, lambda: self._name_and_make(audio, Path(audio[0]).stem.replace("_", " ")[:30]))
        elif texts:
            try:
                content = "\n\n".join(p.read_text(encoding="utf-8", errors="replace") for p in texts)
            except OSError as e:
                messagebox.showerror("Mynah", f"Couldn't read that file.\n\n{e}")
                return event.action
            if texts[0].suffix.lower() == ".srt":
                content = re.sub(r"^\d+\s*$|^\d\d:\d\d:\d\d[,.]\d+ --> .*$", "", content, flags=re.M)
            self.text.delete("1.0", "end")
            self.text.insert("1.0", re.sub(r"\n{3,}", "\n\n", content).strip())
            self.set_status(f"📄 Loaded text from {texts[0].name}", OK_TEXT)
        else:
            messagebox.showinfo("Mynah", "Drop audio files (wav, mp3, m4a…) to make a voice, "
                                         "or a .txt file to load text.")
        return event.action

    # ============================================================ helpers
    def run_bg(self, fn, *args):
        def wrapper():
            try:
                fn(*args)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self.events.put(("error", str(e)))
        threading.Thread(target=wrapper, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                getattr(self, f"on_{kind}")(payload)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def set_status(self, msg, color=MUTED):
        self.status.configure(text=msg, text_color=color)

    def stop_spinner(self, value=0.0):
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.progress.set(value)

    def start_spinner(self):
        self.progress.configure(mode="indeterminate")
        self.progress.start()

    def set_busy(self, busy, msg=None, stoppable=False):
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.rec_btn.configure(state=state)
        self.files_btn.configure(state=state)
        self.engine_menu.configure(state=state)
        if busy and stoppable:
            self.speak_btn.configure(state="normal", text="✖   STOP", fg_color=RED, hover_color=RED_HOVER,
                                     command=self.request_stop)
        elif busy:
            self.speak_btn.configure(state="disabled", text="⏳   Please wait…")
        else:
            self.speak_btn.configure(state="normal", text="🔊   SPEAK", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                     command=self.speak)
        if msg is not None:
            self.set_status(msg)

    def refresh_voices(self, select=None):
        voices = Engine.list_voices()
        self.voice_menu.configure(values=voices or ["(no voices yet)"])
        if select and select in voices:
            self.voice_var.set(select)
        elif self.voice_var.get() not in voices:
            self.voice_var.set(voices[0] if voices else "(no voices yet)")

    # ============================================================ engine
    def _start_server_and_engine(self):
        self.server_on = self.voice_server.take_over()
        self._load_engine(self.engine_name)

    def _load_engine(self, name=DEFAULT_ENGINE):
        try:
            device = self.engine.load(name)
        except ImportError as e:
            raise RuntimeError(f"Setup isn't finished ({e}).\n\nClose Mynah, double-click setup.bat, "
                               "then start Mynah again.") from e
        self.events.put(("loaded", device))

    def on_loaded(self, device):
        self.stop_spinner()
        self.set_busy(False)
        if self.server_on:
            self.voice_server.set_ready(device)
        name = self.engine.engine_name or DEFAULT_ENGINE
        self.engine_name = name
        self.engine_var.set(name)
        self.engine_desc.configure(text=ENGINES[name])
        self.engine_menu.configure(state="normal")
        save_settings(engine=name)
        if device == "cuda":
            self.set_status(f"✅ Ready! ({name}, using your graphics card)", OK_TEXT)
        else:
            self.set_status("✅ Ready — but running on the CPU, so it will be slow. Updating your NVIDIA "
                            "driver and re-running setup.bat may fix that.", WARN_TEXT)

    def on_error(self, msg):
        self.stop_spinner()
        self.set_busy(False)
        self.engine_menu.configure(state="normal")
        if self.engine.engine_name and self.engine_var.get() != self.engine.engine_name:
            self.engine_var.set(self.engine.engine_name)
            self.engine_desc.configure(text=ENGINES[self.engine.engine_name])
        self.set_status(f"❌ {msg}", ERR_TEXT)
        messagebox.showerror("Mynah", msg)

    def on_status(self, msg):
        self.set_status(msg)

    def on_server_request(self, info):
        who, what = info
        if not self.busy:
            self.set_status(f"🔌 {what.capitalize()} for another app ({who})…")

    # ============================================================ updates
    def check_updates(self, manual=False):
        if manual:
            self.check_btn.configure(text="Checking…")

        def work():
            try:
                info = updater.check()
            except Exception as e:  # noqa: BLE001
                info = {"error": str(e)}
            self.events.put(("update_info", (info, manual)))
        threading.Thread(target=work, daemon=True).start()

    def on_update_info(self, data):
        info, manual = data
        self.check_btn.configure(text="Check for updates")
        if "error" in info:
            if manual:
                messagebox.showwarning("Mynah", f"Couldn't check for updates (are you online?)\n\n{info['error']}")
            return
        if info["available"]:
            self.update_info = info
            self.update_label.configure(text=f"✨  A new version is available: {info['latest']}  "
                                             f"(you have {info['current']})")
            self.update_bar.pack(fill="x", padx=24, pady=(10, 0), after=self.header_anchor)
        elif manual:
            messagebox.showinfo("Mynah", f"You're up to date! (version {info['current']})")

    def do_update(self):
        info = self.update_info or {}
        if self.busy:
            messagebox.showinfo("Mynah", "Wait until it finishes, then update.")
            return
        msg = f"Update Mynah to version {info.get('latest', '?')}?\n\nYour voices and saved audio are kept."
        if info.get("notes"):
            msg += f"\n\nWhat's new:\n{info['notes'][:800]}"
        if not messagebox.askyesno("Update Mynah", msg):
            return
        self.update_btn.configure(state="disabled", text="Updating…")

        def work():
            try:
                new = updater.apply_update(progress=lambda m: self.events.put(("update_progress", m)))
                self.events.put(("updated", new))
            except Exception as e:  # noqa: BLE001
                self.events.put(("update_failed", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def on_update_progress(self, msg):
        self.update_label.configure(text=msg)

    def on_update_failed(self, err):
        self.update_btn.configure(state="normal", text="⬇  Update now")
        messagebox.showerror("Mynah", f"The update didn't work. Try again later, or run update.bat.\n\n{err}")

    def on_updated(self, version):
        self.update_label.configure(text=f"✅  Updated to {version}!")
        if messagebox.askyesno("Mynah", f"Updated to version {version}.\n\nRestart Mynah now to use it?"):
            self.restart()

    def restart(self):
        import subprocess
        stop_audio()
        launcher = updater.APP_DIR / "Start Mynah.bat"
        if sys.platform.startswith("win") and launcher.exists():
            subprocess.Popen(["cmd", "/c", str(launcher)], cwd=str(updater.APP_DIR),
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        else:
            subprocess.Popen([sys.executable, str(updater.APP_DIR / "launch.py")], cwd=str(updater.APP_DIR))
        self.destroy()
        import os
        os._exit(0)

    # ============================================================ settings / engine
    def set_theme(self, value):
        ctk.set_appearance_mode(value.lower())
        save_settings(theme=value)

    def choose_engine(self, name):
        if name == self.engine.engine_name:
            return
        if self.busy:
            self.engine_var.set(self.engine.engine_name or self.engine_name)
            return
        if name == "Qwen3-TTS" and not qwen_installed():
            self.engine_var.set(self.engine.engine_name or DEFAULT_ENGINE)
            if messagebox.askyesno("Install Qwen3-TTS?",
                                   "Qwen3-TTS needs a one-time extra install (about 3 GB, 5–15 minutes).\n\n"
                                   "Start it now? A black window will show the progress. When it says Done, "
                                   "pick Qwen3-TTS here again."):
                self.launch_installer("install-qwen.bat")
            return
        self.engine_desc.configure(text=ENGINES[name])
        self.set_busy(True, f"Switching to {name}… (the first time it downloads the model — a few GB)")
        self.start_spinner()
        self.run_bg(self._load_engine, name)

    @staticmethod
    def launch_installer(bat):
        import os
        import subprocess
        path = updater.APP_DIR / bat
        if sys.platform.startswith("win"):
            subprocess.Popen(["cmd", "/c", "start", "", str(path)], cwd=str(updater.APP_DIR))
        else:
            os.system(f'"{path}" &')

    def insert_sound(self, choice):
        self.sound_menu.set("😄  Add sound…")
        if not choice.startswith("["):
            return
        if self.engine.engine_name != "Chatterbox Turbo":
            if messagebox.askyesno("Sound tags", f"{choice} only works with the Chatterbox Turbo engine "
                                                 "(other engines skip it).\n\nSwitch to Chatterbox Turbo now?"):
                self.engine_var.set("Chatterbox Turbo")
                self.choose_engine("Chatterbox Turbo")
        box = getattr(self.text, "_textbox", self.text)
        box.insert("insert", f" {choice} ")
        box.focus_set()

    def open_pronunciations(self):
        PronunciationDialog(self)

    def open_merge(self):
        if self.engine.engine_name == "Qwen3-TTS":
            messagebox.showinfo("Merge voices", "Merging works with the Chatterbox engines. You can still make "
                                                "merged voices here, but to preview them switch the engine to "
                                                "Chatterbox or Chatterbox Turbo.")
        MergeDialog(self)

    def preview_merge(self, parts, text, dialog):
        self.set_busy(True, "Previewing the merged voice…")
        self.start_spinner()

        def work():
            try:
                path = self.engine.preview_merge(parts, text, self.style_var.get())
                self.events.put(("merge_preview", (dialog, True, path)))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self.events.put(("merge_preview", (dialog, False, str(e))))
        threading.Thread(target=work, daemon=True).start()

    def on_merge_preview(self, data):
        dialog, ok, result = data
        self.stop_spinner()
        self.set_busy(False, "")
        if ok:
            play_wav(result)
            dialog.preview_done(True, "▶ Playing the preview. Adjust the sliders and try again, or save it.")
        else:
            dialog.preview_done(False, f"❌ {result}")

    def say_test(self, text):
        v = self.current_voice()
        if not text.strip():
            return
        if not v:
            messagebox.showinfo("Mynah", "Pick a voice in step 1 first.")
            return
        if self.busy:
            return
        self.set_busy(True, f"Testing “{text}”…")
        self.run_bg(self._say, v, text)

    def _say(self, voice, text):
        self.events.put(("said", self.engine.say(voice, text, self.style_var.get())))

    def on_said(self, path):
        self.set_busy(False, "")
        play_wav(path)

    def edit_transcript(self):
        v = self.current_voice()
        if not v:
            messagebox.showinfo("Mynah", "Pick a voice first.")
            return
        if self.engine.is_merged(v):
            info = self.engine.voice_info(v)
            messagebox.showinfo("Merged voice", f"“{v}” is a merged voice: {info.get('mix', '')}.\n\n"
                                "To improve it for Qwen3-TTS, add a transcript to its strongest voice.")
            return
        current = self.engine.transcript(v)
        if not current and self.engine.voice_info(v).get("recorded"):
            current = READ_ALOUD  # recorded in Mynah: probably the read-aloud text (check it!)
        text = AskDialog.ask(self, "Voice transcript (optional)",
                             f"Type exactly what is said in “{v}”'s sample (▶ Hear it to check).\n"
                             "This only helps the Qwen3-TTS engine sound more like them. Leave empty to skip.",
                             value=current, multiline=True)
        if text is not None:
            self.engine.set_transcript(v, text)
            self.set_status("📝 Transcript saved." if text else "📝 Transcript cleared.", OK_TEXT)

    # ============================================================ voices
    def new_voice(self):
        files = filedialog.askopenfilenames(
            title="Pick audio files of ONE person talking",
            filetypes=[("Audio files", " ".join(f"*{t}" for t in AUDIO_TYPES)), ("All files", "*.*")])
        if files:
            self._name_and_make(list(files), Path(files[0]).stem.replace("_", " ")[:30])

    def record_voice(self):
        d = RecordDialog(self)
        self.wait_window(d)
        if d.result:
            self._name_and_make([str(d.result)], "My voice", extra={"recorded": True})

    def _name_and_make(self, files, guess, extra=None):
        count = f"{len(files)} file{'s' if len(files) != 1 else ''}"
        name = AskDialog.ask(self, "Name this voice",
                             f"What should this voice be called? ({count})\n"
                             "Short and simple, e.g. Mike — you'll use it in [brackets] for conversations.",
                             value=guess)
        if not name or not Engine.clean_name(name):
            return
        if Engine.clean_name(name) in Engine.list_voices():
            if not messagebox.askyesno("Replace?", f"A voice called “{name}” already exists. Replace it?"):
                return
        self.set_busy(True, "Making the voice…")
        self.start_spinner()
        self.run_bg(self._make_voice, name, list(files), self.clean_var.get(), extra)

    def _make_voice(self, name, files, clean, extra=None):
        result = self.engine.create_voice(name, files, clean=clean, extra_info=extra,
                                          progress=lambda m: self.events.put(("status", m)))
        self.events.put(("voice_made", result))

    def on_voice_made(self, result):
        name, secs, notes = result
        self.stop_spinner()
        self.set_busy(False)
        self.refresh_voices(select=name)
        tip = "  Tip: a bit more audio (10–20 s) usually sounds better." if secs < 6 else ""
        extra = f" — {', '.join(notes)}" if notes else ""
        self.set_status(f"✅ Voice “{name}” saved ({secs:.0f} s of audio{extra}).{tip}  Click ▶ Hear it to check.",
                        OK_TEXT)

    def current_voice(self):
        v = self.voice_var.get()
        return v if v in Engine.list_voices() else None

    def hear_voice(self):
        v = self.current_voice()
        if v and self.engine.is_merged(v):
            if not self.engine.ready:
                messagebox.showinfo("Mynah", "Wait until the voice engine is ready.")
                return
            self.say_test(f"Hi! This is {v}, a merged voice.")
        elif v:
            play_wav(Engine.reference_path(v))
        else:
            messagebox.showinfo("Mynah", "Make a voice first — drop audio files in step 1, or Record.")

    def delete_voice(self):
        v = self.current_voice()
        users = self.engine.used_by(v) if v else []
        warn = f"\n\nThese merged voices use it and will stop working: {', '.join(users)}" if users else ""
        if v and messagebox.askyesno("Delete voice", f"Delete the voice “{v}”?{warn}"):
            self.engine.delete_voice(v)
            self.refresh_voices()

    def add_speaker(self):
        v = self.current_voice()
        if not v:
            messagebox.showinfo("Mynah", "Pick a voice in step 1 first — its name gets added as [Name].")
            return
        box = getattr(self.text, "_textbox", self.text)
        idx = box.index("insert")
        prefix = "" if idx.endswith(".0") else "\n"
        box.insert("insert", f"{prefix}[{v}] ")
        box.focus_set()

    # ============================================================ speaking
    def fx(self):
        return {"enhance": bool(self.enh_var.get()), "speed": round(float(self.speed_var.get()), 2),
                "pitch": round(float(self.pitch_var.get()), 1), "preset": self.preset_var.get(),
                "loudness": bool(self.loud_var.get())}

    def reset_fx(self):
        self.preset_var.set("Natural")
        self.speed_var.set(1.0)
        self.pitch_var.set(0.0)
        self.speed_lbl.configure(text="1.00×")
        self.pitch_lbl.configure(text="0")
        self.enh_var.set(False)
        self.loud_var.set(True)

    def speak(self):
        voice = self.current_voice()
        text = self.text.get("1.0", "end").strip()
        if not voice:
            messagebox.showinfo("Mynah", "Step 1 first: drop some audio files of a voice, or click Record.")
            return
        if not text:
            messagebox.showinfo("Mynah", "Step 2 first: type something for the voice to say.")
            return
        stop_audio()
        self.stop_flag = False
        self.progress.set(0)
        self.set_busy(True, "Getting the voice ready…", stoppable=True)
        self.run_bg(self._speak, voice, text, self.style_var.get(), self.fx(), self.fmt_var.get(),
                    bool(self.subs_var.get()))

    def request_stop(self):
        self.stop_flag = True
        self.set_status("Stopping after this sentence…")

    def _speak(self, voice, text, style, fx, fmt, subs=False):
        take = self.engine.make_take(voice, text, style,
                                     on_progress=lambda i, n, v: self.events.put(("progress", (i, n, v))),
                                     should_stop=lambda: self.stop_flag)
        if take is None:
            self.events.put(("spoken", None))
            return
        self.events.put(("status", "Finishing the sound…"))
        play, saved, notes = self.engine.render(take, fx, fmt, subtitles=subs)
        self.events.put(("spoken", (take, play, saved, notes)))

    def on_progress(self, data):
        i, n, v = data
        self.progress.set(i / max(n, 1))
        if i < n:
            self.set_status(f"Speaking… part {i + 1} of {n}  ({v})")

    def on_spoken(self, result):
        self.set_busy(False)
        if result is None:
            self.progress.set(0)
            self.set_status("Stopped.")
            return
        take, play_path, saved, notes = result
        self.take = take
        self.progress.set(1)
        self.fill_lines()
        self.show_result(play_path, saved, notes)

    def show_result(self, play_path, saved, notes, msg="✅ Done!"):
        self.last_output = play_path
        self.last_name = saved.stem
        extra = f"  ({', '.join(notes)})" if notes else ""
        self.set_status(f"{msg} Saved as {saved.name}{extra}", OK_TEXT)
        play_wav(play_path)

    def play_last(self):
        if self.last_output and Path(self.last_output).exists():
            play_wav(self.last_output)

    def save_as(self):
        if not self.last_output:
            messagebox.showinfo("Mynah", "Press SPEAK first, then you can save it.")
            return
        ext = ".mp3" if self.fmt_var.get() == "MP3" else ".wav"
        types = [("MP3 audio", "*.mp3"), ("WAV audio", "*.wav")]
        dest = filedialog.asksaveasfilename(defaultextension=ext, initialfile=self.last_name + ext,
                                            filetypes=types if ext == ".mp3" else types[::-1])
        if dest:
            try:
                convert_audio(self.last_output, dest)
                self.set_status(f"💾 Saved to {dest}", OK_TEXT)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Mynah", f"Couldn't save that file.\n\n{e}")

    # ============================================================ sound & lines
    def need_take(self):
        if self.take is None:
            messagebox.showinfo("Mynah", "Press SPEAK first.")
            return False
        return not self.busy

    def apply_fx(self):
        if not self.need_take():
            return
        stop_audio()
        self.set_busy(True, "Applying sound…")
        self.start_spinner()
        self.run_bg(self._apply_fx, self.fx(), self.fmt_var.get(), bool(self.subs_var.get()))

    def _apply_fx(self, fx, fmt, subs):
        self.events.put(("rendered", self.engine.render(self.take, fx, fmt, subtitles=subs)))

    def on_rendered(self, data):
        self.stop_spinner(1)
        self.set_busy(False)
        self.show_result(*data, msg="✅ Sound updated!")

    def fill_lines(self, highlight=None):
        for w in self.line_rows:
            w.destroy()
        self.line_rows = []
        self.lines_empty.pack_forget()
        multi = len({l["voice"] for l in self.take["lines"]}) > 1
        for i, line in enumerate(self.take["lines"]):
            row = ctk.CTkFrame(self.lines_frame, fg_color=ROW_ACTIVE if i == highlight else ROW_BG,
                               corner_radius=10)
            row.pack(fill="x", padx=4, pady=3)
            row.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(row, text=f"{i + 1}", width=26, font=self.fonts["button"],
                         text_color=MUTED).grid(row=0, column=0, padx=(8, 0), pady=8, sticky="n")
            who = f"[{line['voice']}]  " if multi else ""
            ctk.CTkLabel(row, text=who + line["text"], font=self.fonts["line"], text_color=TEXT, anchor="w",
                         justify="left", wraplength=290).grid(row=0, column=1, sticky="ew", padx=8, pady=8)
            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.grid(row=0, column=2, padx=(0, 6), pady=6, sticky="n")
            for sym, fn, tip_color in (("▶", self.play_line, SOFT), ("↻", self.redo_line, GREEN),
                                       ("✎", self.edit_line, SOFT)):
                is_green = tip_color is GREEN
                ctk.CTkButton(btns, text=sym, width=32, height=30, corner_radius=8, font=self.fonts["button"],
                              fg_color=GREEN if is_green else SOFT,
                              hover_color=GREEN_HOVER if is_green else SOFT_HOVER,
                              text_color="white" if is_green else TEXT,
                              command=lambda i=i, fn=fn: fn(i)).pack(side="left", padx=2)
            self.line_rows.append(row)

    def play_line(self, i):
        if not self.need_take():
            return
        stop_audio()
        self.set_busy(True, f"Playing line {i + 1}…")
        self.run_bg(self._play_line, i, self.fx())

    def _play_line(self, i, fx):
        play, _, _ = self.engine.render(self.take, fx, only=i)
        self.events.put(("line_ready", (i, play)))

    def on_line_ready(self, data):
        i, play = data
        self.set_busy(False, f"▶ Line {i + 1}")
        play_wav(play)

    def redo_line(self, i, new_text=None):
        if not self.need_take():
            return
        stop_audio()
        if 0 <= i < len(self.line_rows):
            self.line_rows[i].configure(fg_color=ROW_ACTIVE)
        self.set_busy(True, f"Redoing line {i + 1}…")
        self.start_spinner()
        self.run_bg(self._redo_line, i, new_text, self.fx(), self.fmt_var.get(), bool(self.subs_var.get()))

    def edit_line(self, i):
        if not self.need_take():
            return
        new = AskDialog.ask(self, "Change words", "Type the new wording for this line.\n"
                            "Tip: spell tricky words the way they sound (e.g. “Kef-ear-man”).",
                            value=self.take["lines"][i]["text"], multiline=True)
        if new:
            self.redo_line(i, new)

    def _redo_line(self, i, new_text, fx, fmt, subs=False):
        self.engine.redo_line(self.take, i, new_text)
        line_play, _, _ = self.engine.render(self.take, fx, only=i)
        play, saved, notes = self.engine.render(self.take, fx, fmt, subtitles=subs)
        self.events.put(("line_redone", (i, line_play, play, saved, notes)))

    def on_line_redone(self, data):
        i, line_play, play, saved, notes = data
        self.stop_spinner(1)
        self.set_busy(False)
        self.fill_lines(highlight=i)
        self.last_output, self.last_name = play, saved.stem
        self.set_status(f"✅ Line {i + 1} redone — playing it now. The saved file is updated too "
                        "(▶ Play to hear everything).", OK_TEXT)
        play_wav(line_play)

    def on_close(self):
        stop_audio()
        try:
            self.engine.unload()
        except Exception:  # noqa: BLE001
            pass
        self.destroy()
        import os
        os._exit(0)


def build():
    """Create the window. Raises if anything goes wrong (launch.py then falls back to the classic window)."""
    ctk.set_appearance_mode("system")
    ctk.set_default_color_theme("blue")
    try:
        return MainWindow()
    except BaseException:
        half_built = getattr(tk, "_default_root", None)
        if half_built is not None:
            try:
                half_built.destroy()
            except Exception:  # noqa: BLE001
                pass
        raise


def main():
    build().mainloop()


if __name__ == "__main__":
    main()
