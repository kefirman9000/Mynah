"""Mynah - simple voice cloning desktop app (modern window).

Drag audio or video files anywhere onto the window to make a voice, drag a .txt file to load text.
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
from engine import (AUDIO_TYPES, VIDEO_TYPES, VOICE_SOURCE_TYPES, DEFAULT_ENGINE, ENGINES, OUTPUT_DIR, SOUND_TAGS, STYLES, TEMP_DIR, Engine,
                    VC_MODELS, seedvc_installed,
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


class MergeScreen(ctk.CTkFrame):
    """Full screen inside the main window (replaces the old pop-up).

    Two tabs:
      Blend voices        - mix saved voices with sliders and options, preview, save.
      Combine clean parts - pick the cleanest bits from several files/voices into ONE voice.
    """

    MAX_SHOWN_UNUSED = 40  # long videos give hundreds of parts; show the best spare ones only

    def __init__(self, app):
        super().__init__(app, fg_color="transparent")
        self.app = app
        f = app.fonts
        self.f = f
        self.rows = {}          # blend: voice -> (on, weight, pct label)
        self.sources = []       # combine: [{"path", "weight"(DoubleVar), "label"}]
        self.pieces = []        # combine: parts found by analyze_sources
        self.piece_vars = []
        self.last_preview = None

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=4, pady=(4, 6))
        ctk.CTkButton(top, text="←  Back", width=90, height=34, font=f["button"], fg_color=SOFT,
                      hover_color=SOFT_HOVER, text_color=TEXT, corner_radius=10,
                      command=app.close_screen).pack(side="left")
        ctk.CTkLabel(top, text="🧬  Merge voices", font=f["h1"], text_color=TEXT).pack(side="left", padx=14)
        self.tab_var = tk.StringVar(value="Blend voices")
        ctk.CTkSegmentedButton(top, values=["Blend voices", "Combine clean parts"], variable=self.tab_var,
                               command=self.show_tab, font=f["button"], height=34).pack(side="right")
        ctk.CTkButton(top, text="■  Stop sound", width=120, height=34, font=f["button"], fg_color=SOFT,
                      hover_color=SOFT_HOVER, text_color=TEXT, corner_radius=10,
                      command=stop_audio).pack(side="right", padx=10)

        self.blend_tab = ctk.CTkFrame(self, fg_color="transparent")
        self.combine_tab = ctk.CTkFrame(self, fg_color="transparent")
        self._build_blend(self.blend_tab)
        self._build_combine(self.combine_tab)
        self.show_tab("Blend voices")

    # ------------------------------------------------------------ helpers
    def _columns(self, parent):
        parent.grid_columnconfigure(0, weight=1, uniform="m")
        parent.grid_columnconfigure(1, weight=1, uniform="m")
        parent.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(parent, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ctk.CTkFrame(parent, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        return left, right

    def _label(self, parent, text, muted=True, **kw):
        return ctk.CTkLabel(parent, text=text, font=self.f["small"] if muted else self.f["body"],
                            text_color=MUTED if muted else TEXT, anchor="w", justify="left", **kw)

    def _menu(self, parent, var, values, command=None, width=200):
        return ctk.CTkOptionMenu(parent, variable=var, values=values, width=width, height=32, command=command,
                                 font=self.f["body"], dropdown_font=self.f["body"], fg_color=SOFT,
                                 button_color=SOFT_HOVER, button_hover_color=DROP_BORDER, text_color=TEXT,
                                 dynamic_resizing=False)

    def show_tab(self, name):
        self.tab_var.set(name)
        (self.combine_tab if name == "Blend voices" else self.blend_tab).pack_forget()
        (self.blend_tab if name == "Blend voices" else self.combine_tab).pack(fill="both", expand=True)

    def refresh(self):
        """Called each time the screen opens (voices may have changed)."""
        self._fill_voice_rows()
        self._update_saved_menus()
        qwen = self.app.engine.engine_name == "Qwen3-TTS" or self.app.engine_name == "Qwen3-TTS"
        self.qwen_note.configure(text="Blending needs Chatterbox or Chatterbox Turbo (pick it above SPEAK). "
                                      "Qwen3-TTS uses only the main voice of a blend." if qwen else "")

    def _bg(self, fn, done, busy_msg):
        return run_job(self.app, fn, done, busy_msg)

    # ============================================================ blend tab
    def _build_blend(self, tab):
        left, right = self._columns(tab)
        b = self.app.card(left, "1", "Pick voices and how much of each",
                          "Tick two or more and drag the sliders. Similar voices blend best.", expand=True, wrap=480)
        self.voice_box = ctk.CTkScrollableFrame(b, fg_color=SOFT, corner_radius=12)
        self.voice_box.pack(fill="both", expand=True)
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        self.app.soft_button(row, "⚖  Even out", self.even_out, width=110).pack(side="left")
        self.app.soft_button(row, "🎲  Surprise me", self.surprise, width=130).pack(side="left", padx=8)
        self.app.soft_button(row, "✖  Clear", self.clear_blend, width=90).pack(side="left")
        row2 = ctk.CTkFrame(b, fg_color="transparent")
        row2.pack(fill="x", pady=(10, 0))
        self._label(row2, "Edit a merged voice:").pack(side="left")
        self.load_var = tk.StringVar(value="—")
        self.load_menu = self._menu(row2, self.load_var, ["—"], command=self.load_merged, width=200)
        self.load_menu.pack(side="left", padx=8)

        o = self.app.card(right, "2", "Options")
        self._label(o, "Rhythm and texture come from").pack(fill="x")
        self.main_var = tk.StringVar(value="Strongest voice")
        self.main_menu = self._menu(o, self.main_var, ["Strongest voice"], width=260)
        self.main_menu.pack(anchor="w", pady=(2, 8))
        self.tone_var = tk.BooleanVar(value=True)
        self.accent_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(o, text="Blend the sound (tone, how deep or bright)", variable=self.tone_var,
                        font=self.f["body"], text_color=TEXT).pack(anchor="w", pady=2)
        ctk.CTkCheckBox(o, text="Blend the way they talk (accent, delivery)", variable=self.accent_var,
                        font=self.f["body"], text_color=TEXT).pack(anchor="w", pady=2)
        self._label(o, "Untick one to keep that part from the main voice only.").pack(fill="x", pady=(2, 0))
        self.qwen_note = self._label(o, "", wraplength=440)
        self.qwen_note.pack(fill="x", pady=(4, 0))

        t = self.app.card(right, "3", "Try it and save", expand=True, wrap=480)
        self.blend_ui = self._try_and_save(t, "Hi there! This is what our merged voice sounds like.",
                                           self.blend_preview, self.blend_save, "e.g. Mix One")

    def _try_and_save(self, parent, sentence, on_preview, on_save, placeholder):
        ui = {}
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x")
        self._label(row, "Test sentence").pack(side="left")
        ui["style"] = tk.StringVar(value="Normal")
        self._menu(row, ui["style"], list(STYLES), width=150).pack(side="right")
        self._label(row, "Style").pack(side="right", padx=6)
        ui["test"] = ctk.CTkTextbox(parent, height=70, font=self.f["body"], wrap="word", corner_radius=10,
                                    border_width=1, border_color=CARD_BORDER)
        ui["test"].insert("1.0", sentence)
        ui["test"].pack(fill="x", pady=(4, 8))
        self._label(parent, "Name for the new voice").pack(fill="x")
        ui["name"] = ctk.CTkEntry(parent, height=34, font=self.f["body"], placeholder_text=placeholder)
        ui["name"].pack(fill="x", pady=(2, 10))
        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.pack(fill="x")
        ui["preview"] = self.app.main_button(btns, "▶  Preview", on_preview, width=120)
        ui["preview"].pack(side="left")
        self.app.soft_button(btns, "↻  Play again", self.play_again, width=110).pack(side="left", padx=8)
        self.app.main_button(btns, "💾  Save voice", on_save, color=GREEN, hover=GREEN_HOVER,
                             width=130).pack(side="left")
        ui["status"] = self._label(parent, "", muted=False, wraplength=440)
        ui["status"].pack(fill="x", pady=(10, 0))
        return ui

    @staticmethod
    def _say(ui, msg, color=MUTED):
        ui["status"].configure(text=msg, text_color=color)

    @staticmethod
    def _test_text(ui):
        return ui["test"].get("1.0", "end").strip() or "Hello there!"

    def play_again(self):
        if self.last_preview and Path(self.last_preview).exists():
            play_wav(self.last_preview)

    def _fill_voice_rows(self):
        keep = {v: (on.get(), w.get()) for v, (on, w, _) in self.rows.items()}
        for w in self.voice_box.winfo_children():
            w.destroy()
        self.rows = {}
        voices = [v for v in Engine.list_voices() if not self.app.engine.is_merged(v)]
        if len(voices) < 2:
            self._label(self.voice_box, "You need at least two of your own (not merged) voices first.\n"
                                        "Tip: the “Combine clean parts” tab makes one voice from several files.",
                        muted=False).pack(pady=30, padx=10)
        for v in voices:
            was_on, was_w = keep.get(v, (False, 50.0))
            row = ctk.CTkFrame(self.voice_box, fg_color=ROW_BG, corner_radius=10)
            row.pack(fill="x", padx=4, pady=3)
            on = tk.BooleanVar(value=was_on)
            weight = tk.DoubleVar(value=was_w)
            ctk.CTkCheckBox(row, text=v, variable=on, width=170, font=self.f["body"], text_color=TEXT,
                            command=self.update_blend).pack(side="left", padx=10, pady=8)
            ctk.CTkButton(row, text="▶", width=32, height=28, fg_color=SOFT, hover_color=SOFT_HOVER,
                          text_color=TEXT, font=self.f["body"],
                          command=lambda v=v: self.hear(v)).pack(side="right", padx=(4, 8))
            pct = ctk.CTkLabel(row, text="", width=44, font=self.f["small"], text_color=MUTED)
            pct.pack(side="right")
            ctk.CTkSlider(row, from_=0, to=100, number_of_steps=100, variable=weight,
                          command=lambda _v: self.update_blend()).pack(side="right", fill="x", expand=True, padx=6)
            self.rows[v] = (on, weight, pct)
        self.update_blend()

    def _update_saved_menus(self):
        merged = [v for v in Engine.list_voices() if self.app.engine.is_merged(v)]
        self.load_menu.configure(values=["—"] + merged)
        self.load_var.set("—")
        own = [v for v in Engine.list_voices() if not self.app.engine.is_merged(v)]
        self.add_voice_menu.configure(values=["＋ Add a saved voice"] + own)
        self.add_voice_var.set("＋ Add a saved voice")

    def blend_parts(self):
        return [{"voice": v, "weight": float(w.get())} for v, (on, w, _) in self.rows.items()
                if on.get() and float(w.get()) > 0]

    def blend_options(self):
        main = self.main_var.get()
        return {"main": "" if main == "Strongest voice" else main,
                "blend_tone": self.tone_var.get(), "blend_accent": self.accent_var.get()}

    def update_blend(self):
        parts = self.blend_parts()
        total = sum(p["weight"] for p in parts) or 1
        chosen = {p["voice"]: p["weight"] for p in parts}
        for v, (_, _, lbl) in self.rows.items():
            lbl.configure(text=f"{round(chosen[v] / total * 100)}%" if v in chosen else "")
        names = ["Strongest voice"] + [p["voice"] for p in parts]
        self.main_menu.configure(values=names)
        if self.main_var.get() not in names:
            self.main_var.set("Strongest voice")

    def even_out(self):
        for on, w, _ in self.rows.values():
            if on.get():
                w.set(50)
        self.update_blend()

    def surprise(self):
        import random

        names = list(self.rows)
        if len(names) < 2:
            return
        pick = set(random.sample(names, random.randint(2, min(3, len(names)))))
        for v, (on, w, _) in self.rows.items():
            on.set(v in pick)
            w.set(random.randint(20, 100) if v in pick else 50)
        self.update_blend()

    def clear_blend(self):
        for on, w, _ in self.rows.values():
            on.set(False)
            w.set(50)
        self.main_var.set("Strongest voice")
        self.tone_var.set(True)
        self.accent_var.set(True)
        self.update_blend()

    def load_merged(self, name):
        if name == "—":
            return
        parts = {p["voice"]: p["weight"] for p in (Engine.merge_parts(name) or [])}
        missing = [v for v in parts if v not in self.rows]
        for v, (on, w, _) in self.rows.items():
            on.set(v in parts)
            w.set(round(parts.get(v, 0.5) * 100) if v in parts else 50)
        opts = Engine.merge_options(name)
        self.tone_var.set(opts["blend_tone"])
        self.accent_var.set(opts["blend_accent"])
        self.update_blend()
        self.main_var.set(opts["main"] if opts["main"] in parts else "Strongest voice")
        ui = self.blend_ui
        ui["name"].delete(0, "end")
        ui["name"].insert(0, name)
        self._say(ui, f"Loaded “{name}”. Change it and save under the same name to update it." +
                  (f"\nMissing voices (deleted?): {', '.join(missing)}" if missing else ""),
                  WARN_TEXT if missing else MUTED)

    def hear(self, voice):
        def done(ok, res):
            if ok:
                self.last_preview = res
                play_wav(res)
            else:
                messagebox.showerror("Mynah", res)
        if not self._bg(lambda: self.app.engine.say(voice, f"Hi! This is {voice}.", "Normal"), done,
                        f"Saying hi as {voice}…"):
            messagebox.showinfo("Mynah", "Mynah is busy — try again in a moment.")

    def blend_preview(self):
        ui = self.blend_ui
        parts = self.blend_parts()
        if len(parts) < 2:
            return self._say(ui, "Tick at least two voices.", WARN_TEXT)
        opts = self.blend_options()
        if not opts["blend_tone"] and not opts["blend_accent"]:
            return self._say(ui, "Tick at least one of the two Blend options.", WARN_TEXT)

        def done(ok, res):
            ui["preview"].configure(state="normal", text="▶  Preview")
            if ok:
                self.last_preview = res
                play_wav(res)
                self._say(ui, "▶ Playing. Adjust the sliders or options and try again, or save it.", OK_TEXT)
            else:
                self._say(ui, f"❌ {res}", ERR_TEXT)
        text, style = self._test_text(ui), ui["style"].get()
        if self._bg(lambda: self.app.engine.preview_merge(parts, text, style, opts), done,
                    "Previewing the merged voice…"):
            ui["preview"].configure(state="disabled", text="Making…")
            self._say(ui, "Making a preview…")
        else:
            self._say(ui, "Mynah is busy — try again in a moment.", WARN_TEXT)

    def blend_save(self):
        ui = self.blend_ui
        try:
            name, mix = self.app.engine.save_merged_voice(ui["name"].get(), self.blend_parts(),
                                                          self.blend_options())
        except ValueError as e:
            return self._say(ui, str(e), ERR_TEXT)
        self.app.refresh_voices(select=name)
        self._update_saved_menus()
        self._say(ui, f"💾 Saved “{name}” ({mix}). It's picked in step 1 — press Back to use it.", OK_TEXT)
        self.app.set_status(f"🧬 Saved merged voice “{name}” ({mix}).", OK_TEXT)

    # ============================================================ combine tab
    def _build_combine(self, tab):
        left, right = self._columns(tab)
        b = self.app.card(left, "1", "Sources",
                          "Add videos, recordings or saved voices. Mynah takes the cleanest bits of each and "
                          "joins them into ONE voice. The slider sets how much comes from each source. If "
                          "more than one person talks in a source, pick who under it.",
                          expand=True, wrap=480)
        self.src_box = ctk.CTkScrollableFrame(b, fg_color=SOFT, corner_radius=12, height=150)
        self.src_box.pack(fill="both", expand=True)
        self.src_empty = self._label(self.src_box, "Drop audio or video files here, or use the buttons below.",
                                     muted=False)
        self.src_empty.pack(pady=30, padx=10)
        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        self.app.soft_button(row, "📁  Add files", self.add_files, width=120).pack(side="left")
        self.add_voice_var = tk.StringVar(value="＋ Add a saved voice")
        self.add_voice_menu = self._menu(row, self.add_voice_var, ["＋ Add a saved voice"],
                                         command=self.add_saved_voice, width=200)
        self.add_voice_menu.pack(side="left", padx=8)

        opt = ctk.CTkFrame(b, fg_color="transparent")
        opt.pack(fill="x", pady=(12, 0))
        self.len_var = tk.DoubleVar(value=18)
        self.len_lbl = self._label(opt, "", muted=False, width=150)
        self.len_lbl.pack(side="left")
        ctk.CTkSlider(opt, from_=8, to=20, number_of_steps=12, variable=self.len_var,
                      command=lambda _v: self._len_text()).pack(side="left", fill="x", expand=True, padx=8)
        self._len_text()
        self.skip_other_var = tk.BooleanVar(value=True)
        self.skip_music_var = tk.BooleanVar(value=True)
        self.combine_clean_var = tk.BooleanVar(value=True)
        for text, var in (("Skip parts that sound like music", self.skip_music_var),
                          ("🧹  Clean up background noise", self.combine_clean_var)):
            ctk.CTkCheckBox(b, text=text, variable=var, font=self.f["body"],
                            text_color=TEXT).pack(anchor="w", pady=2)
        self.find_btn = self.app.main_button(b, "🔍  Find clean parts", self.find_parts, width=190)
        self.find_btn.pack(anchor="w", pady=(10, 0))

        p = self.app.card(right, "2", "Clean parts",
                          "Ticked parts go into the voice, top to bottom. The first few count most, so put "
                          "the best ones on top. Click ▶ to listen.", expand=True, wrap=480)
        self.piece_box = ctk.CTkScrollableFrame(p, fg_color=SOFT, corner_radius=12, height=170)
        self.piece_box.pack(fill="both", expand=True)
        self._label(self.piece_box, "Add sources, then click “Find clean parts”.", muted=False).pack(pady=30)
        self.total_lbl = self._label(p, "")
        self.total_lbl.pack(fill="x", pady=(6, 6))
        self.combine_ui = self._try_and_save(p, "Hi there! This is my new voice, made from the best bits.",
                                             self.combine_preview, self.combine_save, "e.g. Narrator")

    def _len_text(self):
        self.len_lbl.configure(text=f"Voice sample: {int(self.len_var.get())} s")

    # ---- sources
    def add_sources(self, paths):
        known = {str(Path(s["path"])) for s in self.sources}
        added = 0
        for pth in paths:
            pth = Path(pth)
            if pth.suffix.lower() not in VOICE_SOURCE_TYPES or str(pth) in known:
                continue
            self.sources.append({"path": str(pth), "weight": tk.DoubleVar(value=50), "title": pth.name})
            known.add(str(pth))
            added += 1
        self._fill_sources()
        if added:
            self._say(self.combine_ui, f"Added {added} source{'s' if added != 1 else ''}. "
                                       "Click “Find clean parts” when you're ready.")

    def add_files(self):
        files = filedialog.askopenfilenames(
            title="Pick audio or video files",
            filetypes=[("Audio & video files", " ".join(f"*{t}" for t in VOICE_SOURCE_TYPES)),
                       ("All files", "*.*")])
        if files:
            self.add_sources(files)

    def add_saved_voice(self, name):
        self.add_voice_var.set("＋ Add a saved voice")
        if name.startswith("＋"):
            return
        files = Engine.voice_source_files(name)
        known = {s["path"] for s in self.sources}
        for k, fp in enumerate(files):
            if str(fp) in known:
                continue
            title = name if len(files) == 1 else f"{name} ({k + 1})"
            self.sources.append({"path": str(fp), "weight": tk.DoubleVar(value=50), "title": f"🎙 {title}"})
        self._fill_sources()

    def remove_source(self, i):
        del self.sources[i]
        self.pieces, self.piece_vars = [], []
        self._fill_sources()
        self._fill_pieces()

    def _fill_sources(self):
        for w in self.src_box.winfo_children():
            w.destroy()
        if not self.sources:
            self._label(self.src_box, "Drop audio or video files here, or use the buttons below.",
                        muted=False).pack(pady=30, padx=10)
            return
        self.src_pcts = []
        for i, src in enumerate(self.sources):
            row = ctk.CTkFrame(self.src_box, fg_color=ROW_BG, corner_radius=10)
            row.pack(fill="x", padx=4, pady=3)
            title = src["title"] if len(src["title"]) <= 26 else src["title"][:24] + "…"
            ctk.CTkLabel(row, text=title, width=180, anchor="w", font=self.f["body"],
                         text_color=TEXT).pack(side="left", padx=10, pady=8)
            ctk.CTkButton(row, text="✕", width=30, height=28, fg_color="transparent", hover_color=SOFT_HOVER,
                          text_color=MUTED, command=lambda i=i: self.remove_source(i)).pack(side="right", padx=6)
            pct = ctk.CTkLabel(row, text="", width=44, font=self.f["small"], text_color=MUTED)
            pct.pack(side="right")
            ctk.CTkSlider(row, from_=0, to=100, number_of_steps=100, variable=src["weight"],
                          command=lambda _v: self._source_pcts()).pack(side="right", fill="x", expand=True, padx=6)
            self.src_pcts.append(pct)
            if src.get("found") is not None:
                self._people_line(i, src)
        self._source_pcts()

    @staticmethod
    def _person_label(p):
        return f"Person {p['id'] + 1} · {fmt_time(p['seconds'])} ({round(p['share'] * 100)}%)"

    def _people_line(self, i, src):
        """Under a source: who to use (when more than one person talks) and how many people."""
        found = src["found"]
        line = ctk.CTkFrame(self.src_box, fg_color=ROW_BG, corner_radius=10)
        line.pack(fill="x", padx=(24, 4), pady=(0, 4))
        if len(found) > 1:
            names = [self._person_label(p) for p in found] + ["Everyone"]
            cur = src.get("speaker", 0)
            var = tk.StringVar(value="Everyone" if cur == "all" else names[min(int(cur), len(found) - 1)])
            ctk.CTkLabel(line, text="👥  Use", font=self.f["body"], text_color=TEXT).pack(side="left", padx=(10, 6))
            self._menu(line, var, names, width=200,
                       command=lambda v, i=i, names=names: self.pick_person(i, "all" if v == "Everyone"
                                                                             else names.index(v))).pack(side="left")
            ctk.CTkButton(line, text="▶", width=30, height=28, fg_color=SOFT, hover_color=SOFT_HOVER, text_color=TEXT,
                          command=lambda i=i: self.hear_person(i)).pack(side="left", padx=6)
        else:
            ctk.CTkLabel(line, text="👤  One person talking", font=self.f["small"],
                         text_color=MUTED).pack(side="left", padx=10, pady=6)
        pv = tk.StringVar(value="Auto" if not src.get("people") else str(src["people"]))
        self._menu(line, pv, ["Auto", "1", "2", "3", "4", "5"], width=70,
                   command=lambda v, i=i: self.set_people(i, None if v == "Auto" else int(v))).pack(side="right", padx=6)
        ctk.CTkLabel(line, text="People", font=self.f["small"], text_color=MUTED).pack(side="right")

    def pick_person(self, i, spk):
        self.sources[i]["speaker"] = spk
        self.find_parts()

    def set_people(self, i, n):
        self.sources[i]["people"] = n
        self.sources[i]["speaker"] = 0
        self.find_parts()

    def hear_person(self, i):
        src = self.sources[i]
        path, spk, people, music = src["path"], src.get("speaker", 0), src.get("people"), self.skip_music_var.get()

        def done(ok, res):
            if ok:
                play_wav(res)
            else:
                self._say(self.combine_ui, f"❌ {res}", ERR_TEXT)
        if not self._bg(lambda: self.app.engine.speaker_sample(path, spk, skip_music=music, people=people), done,
                        "Getting a sample…"):
            self._say(self.combine_ui, "Mynah is busy — try again in a moment.", WARN_TEXT)

    def start_with(self, path, name="", clean=True):
        """Open with one file (from the main window) whose clip has several people in it."""
        self.show_tab("Combine clean parts")
        self.sources = [{"path": str(path), "weight": tk.DoubleVar(value=50), "title": Path(path).name}]
        self.pieces, self.piece_vars = [], []
        self.combine_clean_var.set(clean)
        ui = self.combine_ui
        ui["name"].delete(0, "end")
        if name:
            ui["name"].insert(0, name)
        self._fill_sources()
        self._fill_pieces()
        self.find_parts(first_msg=True)

    def _source_pcts(self):
        total = sum(s["weight"].get() for s in self.sources) or 1
        for s, lbl in zip(self.sources, self.src_pcts):
            lbl.configure(text=f"{round(s['weight'].get() / total * 100)}%")

    # ---- parts
    def find_parts(self, first_msg=False):
        ui = self.combine_ui
        if not self.sources:
            return self._say(ui, "Add at least one source first.", WARN_TEXT)
        if sum(s["weight"].get() for s in self.sources) <= 0:
            return self._say(ui, "Move at least one source slider above zero.", WARN_TEXT)
        srcs = [{"path": s["path"], "weight": s["weight"].get(), "title": s["title"].replace("🎙 ", ""),
                 "speaker": s.get("speaker", 0), "people": s.get("people")} for s in self.sources]
        target, other, music = float(self.len_var.get()), True, self.skip_music_var.get()
        def say(m):  # progress from the worker thread, shown on this screen
            self.app.events.put(("call", lambda: self._say(ui, m)))

        def done(ok, res):
            self.find_btn.configure(state="normal", text="🔍  Find clean parts")
            if not ok:
                return self._say(ui, f"❌ {res}", ERR_TEXT)
            self.pieces, notes, people = res
            for src, found in zip(self.sources, people):
                src["found"] = found
            self._fill_sources()
            self._fill_pieces()
            extra = f" ({'; '.join(notes)})" if notes else ""
            many = [i for i, f in enumerate(people) if len(f) > 1]
            if first_msg and many:
                n = len(people[many[0]])
                self._say(ui, f"👥 {n} people are talking in this clip. Pick who to use under the file "
                              "(▶ plays a sample), check the parts, then Save voice.", WARN_TEXT)
                return
            who = " Pick who to use under each file with more than one person." if many else ""
            self._say(ui, f"Found {len(self.pieces)} parts{extra}. The best ones are ticked.{who} "
                          "Listen, untick any you don't like, then Preview.", OK_TEXT)
        if self._bg(lambda: self.app.engine.analyze_sources(srcs, target, other, music, say), done,
                    "Finding clean parts…"):
            self.find_btn.configure(state="disabled", text="Working…")
        else:
            self._say(ui, "Mynah is busy — try again in a moment.", WARN_TEXT)

    def _fill_pieces(self):
        for w in self.piece_box.winfo_children():
            w.destroy()
        self.piece_vars = []
        if not self.pieces:
            self._label(self.piece_box, "Add sources, then click “Find clean parts”.", muted=False).pack(pady=30)
            self._update_total()
            return
        spare = 0
        for i, pc in enumerate(self.pieces):
            var = tk.BooleanVar(value=pc["use"])
            self.piece_vars.append(var)
            if not pc["use"]:
                spare += 1
                if spare > self.MAX_SHOWN_UNUSED:
                    continue
            row = ctk.CTkFrame(self.piece_box, fg_color=ROW_ACTIVE if pc["use"] else ROW_BG, corner_radius=8)
            row.pack(fill="x", padx=4, pady=2)
            name = pc["name"] if len(pc["name"]) <= 18 else pc["name"][:16] + "…"
            label = f"{name}  {fmt_time(pc['s'])}–{fmt_time(pc['e'])}  ({pc['e'] - pc['s']:.1f} s)"
            src = self.sources[pc["src"]] if pc["src"] < len(self.sources) else {}
            if len(src.get("found") or []) > 1:
                label += f"  · person {pc.get('spk', 0) + 1}"
            ctk.CTkCheckBox(row, text=label, variable=var, font=self.f["small"], text_color=TEXT,
                            command=lambda i=i, r=row: self._toggle_piece(i, r)).pack(side="left", padx=8, pady=5)
            for txt, cmd in (("↓", lambda i=i: self.move_piece(i, 1)), ("↑", lambda i=i: self.move_piece(i, -1)),
                             ("▶", lambda i=i: self.play_piece(i))):
                ctk.CTkButton(row, text=txt, width=28, height=26, fg_color=SOFT, hover_color=SOFT_HOVER,
                              text_color=TEXT, font=self.f["small"], command=cmd).pack(side="right", padx=2)
            if pc["why"]:
                ctk.CTkLabel(row, text=pc["why"], font=self.f["small"], text_color=WARN_TEXT).pack(side="right",
                                                                                                    padx=6)
        if spare > self.MAX_SHOWN_UNUSED:
            self._label(self.piece_box, f"…and {spare - self.MAX_SHOWN_UNUSED} more spare parts (lower quality).").pack(
                pady=6)
        self._update_total()

    def _toggle_piece(self, i, row):
        self.pieces[i]["use"] = self.piece_vars[i].get()
        row.configure(fg_color=ROW_ACTIVE if self.pieces[i]["use"] else ROW_BG)
        self._update_total()

    def move_piece(self, i, d):
        j = i + d
        if 0 <= j < len(self.pieces):
            self.pieces[i], self.pieces[j] = self.pieces[j], self.pieces[i]
            self._fill_pieces()

    def play_piece(self, i):
        import soundfile as sf

        path = TEMP_DIR / "piece.wav"
        sf.write(path, self.app.engine.piece_audio(self.pieces[i]), 24000)
        play_wav(path)

    def _update_total(self):
        use = [pc for pc in self.pieces if pc["use"]]
        secs = sum(pc["e"] - pc["s"] for pc in use) + 0.25 * len(use)
        srcs = len({pc["src"] for pc in use})
        if not use:
            self.total_lbl.configure(text="", text_color=MUTED)
            return
        msg = f"Using {min(secs, 20):.1f} s from {len(use)} part{'s' if len(use) != 1 else ''} " \
              f"({srcs} source{'s' if srcs != 1 else ''})."
        if secs > 21:
            msg += " Only the first 20 s are kept."
        elif secs < 8:
            msg += " Aim for 10–20 s: tick a few more."
        self.total_lbl.configure(text=msg, text_color=WARN_TEXT if secs < 8 or secs > 21 else MUTED)

    def combine_preview(self):
        ui = self.combine_ui
        if not any(pc["use"] for pc in self.pieces):
            return self._say(ui, "Find clean parts first, and keep at least one ticked.", WARN_TEXT)
        pieces = [dict(pc) for pc in self.pieces]
        clean, text, style = self.combine_clean_var.get(), self._test_text(ui), ui["style"].get()
        eng = self.app.engine

        def done(ok, res):
            ui["preview"].configure(state="normal", text="▶  Preview")
            if ok:
                self.last_preview = res
                play_wav(res)
                self._say(ui, "▶ Playing. Change the ticked parts or their order and try again, or save it.",
                          OK_TEXT)
            else:
                self._say(ui, f"❌ {res}", ERR_TEXT)
        if self._bg(lambda: eng.preview_reference(eng.build_reference(pieces, clean), text, style), done,
                    "Previewing the combined voice…"):
            ui["preview"].configure(state="disabled", text="Making…")
            self._say(ui, "Making a preview…")
        else:
            self._say(ui, "Mynah is busy — try again in a moment.", WARN_TEXT)

    def combine_save(self):
        ui = self.combine_ui
        name = ui["name"].get()
        if Engine.clean_name(name) in Engine.list_voices() and not messagebox.askyesno(
                "Mynah", f"Replace the voice “{Engine.clean_name(name)}”?"):
            return
        pieces = [dict(pc) for pc in self.pieces]
        srcs = [{"path": s["path"]} for s in self.sources]
        clean = self.combine_clean_var.get()

        def done(ok, res):
            if not ok:
                return self._say(ui, f"❌ {res}", ERR_TEXT)
            vname, secs = res
            self.app.refresh_voices(select=vname)
            self._update_saved_menus()
            self._fill_voice_rows()
            self._say(ui, f"💾 Saved “{vname}” ({secs:.0f} s). It's picked in step 1 — press Back to use it.",
                      OK_TEXT)
            self.app.set_status(f"✅ Saved voice “{vname}”, made from the best parts of your sources.", OK_TEXT)
        if not self._bg(lambda: self.app.engine.save_combined_voice(name, pieces, srcs, clean), done,
                        "Saving the voice…"):
            self._say(ui, "Mynah is busy — try again in a moment.", WARN_TEXT)


class ConvertScreen(ctk.CTkFrame):
    """Voice changer: re-voice the speech in a video or audio clip as one of your voices."""

    def __init__(self, app):
        super().__init__(app, fg_color="transparent")
        self.app = app
        f = app.fonts
        self.f = f
        self.src = None
        self.result = None      # (output file, preview wav)
        self.stop_flag = False

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=4, pady=(4, 6))
        ctk.CTkButton(top, text="←  Back", width=90, height=34, font=f["button"], fg_color=SOFT,
                      hover_color=SOFT_HOVER, text_color=TEXT, corner_radius=10,
                      command=app.close_screen).pack(side="left")
        ctk.CTkLabel(top, text="🎭  Voice changer", font=f["h1"], text_color=TEXT).pack(side="left", padx=14)
        ctk.CTkButton(top, text="■  Stop sound", width=120, height=34, font=f["button"], fg_color=SOFT,
                      hover_color=SOFT_HOVER, text_color=TEXT, corner_radius=10,
                      command=stop_audio).pack(side="right")
        ctk.CTkLabel(top, text="Make the speech in a video or audio clip sound like one of your voices.",
                     font=f["body"], text_color=MUTED).pack(side="left", pady=(4, 0))

        cols = ctk.CTkFrame(self, fg_color="transparent")
        cols.pack(fill="both", expand=True)
        cols.grid_columnconfigure(0, weight=1, uniform="c")
        cols.grid_columnconfigure(1, weight=1, uniform="c")
        cols.grid_rowconfigure(0, weight=1)
        left = ctk.CTkFrame(cols, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ctk.CTkFrame(cols, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        # ---- 1. the clip
        b = app.card(left, "1", "Video or audio clip",
                     "Clear speech works best. The words and timing stay the same; only the voice changes.",
                     wrap=480)
        self.drop = ctk.CTkFrame(b, fg_color=DROP_BG, border_color=DROP_BORDER, border_width=2, corner_radius=14)
        self.drop.pack(fill="x")
        self.drop_title = ctk.CTkLabel(self.drop, text="🎬  Drop a video or audio clip here" if app.dnd
                                       else "🎬  Pick a video or audio clip", font=f["h2"], text_color=TEXT)
        self.drop_title.pack(side="left", padx=16, pady=14)
        self.drop_sub = self.drop_title  # (kept for drag & drop registration)
        app.main_button(self.drop, "📁  Browse", self.browse, width=110).pack(side="right", padx=12)
        self.file_lbl = ctk.CTkLabel(b, text="No clip picked yet.", font=f["body"], text_color=MUTED, anchor="w",
                                     justify="left", wraplength=480)
        self.file_lbl.pack(fill="x", pady=(8, 0))
        # who talks in the clip, and what each person becomes
        self.people = None          # [{"id", "seconds", "share"}] once found
        self.people_vars = {}       # person id -> StringVar (a voice name, NEW, or KEEP)
        pv = ctk.CTkFrame(b, fg_color=SOFT, corner_radius=12)
        pv.pack(fill="x", pady=(10, 0))
        prow = ctk.CTkFrame(pv, fg_color="transparent")
        prow.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkLabel(prow, text="👥  Voices in this clip", font=f["button"], text_color=TEXT).pack(side="left")
        self.people_n_var = tk.StringVar(value="Auto")
        ctk.CTkOptionMenu(prow, variable=self.people_n_var, values=["Auto", "1", "2", "3", "4", "5"], width=70, height=28,
                          font=f["small"], command=lambda _v: self.find_people() if self.people is not None else None
                          ).pack(side="right")
        ctk.CTkLabel(prow, text="People", font=f["small"], text_color=MUTED).pack(side="right", padx=6)
        self.people_btn = app.soft_button(prow, "🔍  Find voices", self.find_people, width=120)
        self.people_btn.pack(side="right", padx=6)
        self.people_box = ctk.CTkFrame(pv, fg_color="transparent")
        self.people_box.pack(fill="x", padx=10, pady=(0, 8))
        self._draw_people()

        # ---- 2. knobs
        k = app.card(left, "2", "Knobs",
                     "Play with these, then ▶ Try it to hear a few seconds. After CONVERT, 🔄 Apply updates "
                     "the saved file in a second, without converting again.", wrap=480, expand=True)
        self.knobs = {}
        # which voice changer model
        mrow = ctk.CTkFrame(k, fg_color="transparent")
        mrow.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(mrow, text="🧠  Model", width=140, anchor="w", font=f["body"], text_color=TEXT).pack(side="left")
        self.model_var = tk.StringVar(value=app.settings.get("vc_model", "Chatterbox"))
        ctk.CTkSegmentedButton(mrow, values=list(VC_MODELS), variable=self.model_var, command=self._model_changed,
                               font=f["small"]).pack(side="left", padx=8)
        qrow = ctk.CTkFrame(k, fg_color="transparent")
        qrow.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(qrow, text="⚡  Speed", width=140, anchor="w", font=f["body"], text_color=TEXT).pack(side="left")
        self.quality_var = tk.StringVar(value=app.settings.get("vc_quality", "Final (best)"))
        ctk.CTkSegmentedButton(qrow, values=["Draft (fast)", "Final (best)"], variable=self.quality_var,
                               command=lambda v: save_settings(vc_quality=v), font=f["small"]).pack(side="left", padx=8)
        self.fp16_var = tk.BooleanVar(value=app.settings.get("vc_fp16", True))
        ctk.CTkCheckBox(qrow, text="Half-precision (faster on Nvidia)", variable=self.fp16_var, font=f["small"],
                        text_color=TEXT, command=lambda: save_settings(vc_fp16=bool(self.fp16_var.get()))).pack(side="left", padx=8)
        self.model_desc = ctk.CTkLabel(k, text="", font=f["small"], text_color=MUTED, justify="left", anchor="w",
                                       wraplength=460)
        self.model_desc.pack(fill="x", padx=(148, 0))
        self.seed_box = ctk.CTkFrame(k, fg_color="transparent")
        self.seed_box.pack(fill="x")
        self.singing_var = tk.BooleanVar(value=app.settings.get("vc_singing", False))
        ctk.CTkCheckBox(self.seed_box, text="🎤  Singing (keeps the melody; needs a new CONVERT)", variable=self.singing_var,
                        font=f["body"], text_color=TEXT,
                        command=lambda: save_settings(vc_singing=bool(self.singing_var.get()))).pack(anchor="w", pady=2)
        self._knob(self.seed_box, "steps", "⚙  Quality steps", 10, 60, 10, 30, lambda v: f"{v:.0f}")
        # only where someone talks
        self.speech_var = tk.BooleanVar(value=app.settings.get("vc_only_speech", True))
        ctk.CTkCheckBox(k, text="🗣  Only where someone talks: music, noise and sounds stay as they were, and it's "
                                "quicker (needs a new CONVERT)", variable=self.speech_var, font=f["body"], text_color=TEXT,
                        command=lambda: save_settings(vc_only_speech=bool(self.speech_var.get()))).pack(anchor="w", pady=(6, 2))
        # keep the music and sounds
        self.bg_var = tk.BooleanVar(value=app.settings.get("vc_keep_bg", False))
        ctk.CTkCheckBox(k, text="🎵  Keep the background (music, sound effects): only the voice is changed "
                                "(needs a new CONVERT)", variable=self.bg_var, font=f["body"], text_color=TEXT,
                        command=lambda: save_settings(vc_keep_bg=bool(self.bg_var.get()))).pack(anchor="w", pady=(6, 2))
        self._knob(k, "bg_level", "🎵  Background level", -12, 6, 18, 0,
                   lambda v: f"{v:+.0f} dB" if round(v) else "as it was")
        self._model_changed(self.model_var.get())
        self._knob(k, "pitch", "🎚  Pitch", -12, 12, 24, 0, lambda v: f"{v:+.0f}" if round(v) else "0")
        self._knob(k, "body", "🫁  Body", -6, 6, 24, 0,
                   lambda v: "bigger" if v > 0.2 else ("smaller" if v < -0.2 else "as is"))
        self._knob(k, "breath", "🌬  Breath & hiss", 0, 100, 20, 30,
                   lambda v: "off" if v < 1 else f"{v:.0f}% less")
        self._knob(k, "clarity", "✨  Clarity", 0, 100, 20, 0,
                   lambda v: "off" if v < 1 else f"{v:.0f}%")
        self._knob(k, "likeness", "🎯  Voice likeness", 0, 100, 20, 30,
                   lambda v: "off" if v < 1 else f"{v:.0f}%")
        self._knob(k, "crisp", "🔪  Crisp consonants", 0, 100, 20, 0,
                   lambda v: "off" if v < 1 else f"{v:.0f}%")
        self._knob(k, "tone", "🌗  Tone", -5, 5, 20, 0,
                   lambda v: "deeper" if v < -0.2 else ("brighter" if v > 0.2 else "even"))
        self._knob(k, "strength", "🎭  Voice strength", 0, 100, 20, 100, lambda v: f"{v:.0f}%")
        self._knob(k, "volume", "🔊  Volume", -12, 6, 18, 0, lambda v: f"{v:+.0f} dB" if round(v) else "0 dB")
        erow = ctk.CTkFrame(k, fg_color="transparent")
        erow.pack(fill="x", pady=(6, 2))
        ctk.CTkLabel(erow, text="✨  Effect", width=140, anchor="w", font=f["body"], text_color=TEXT).pack(side="left")
        self.effect_var = tk.StringVar(value="Natural")
        ctk.CTkOptionMenu(erow, variable=self.effect_var, values=audiofx.PRESETS, width=150, height=30,
                          font=f["body"], dropdown_font=f["body"], fg_color=SOFT, button_color=SOFT_HOVER,
                          button_hover_color=DROP_BORDER, text_color=TEXT).pack(side="left")
        self.enhance_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(erow, text="Enhance", variable=self.enhance_var, font=f["body"],
                        text_color=TEXT).pack(side="left", padx=14)
        self.clean_var = tk.BooleanVar(value=False)
        self.loud_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(k, text="📏  Even loudness (off = same level as the clip)", variable=self.loud_var,
                        font=f["body"], text_color=TEXT).pack(anchor="w", pady=(8, 2))
        self.match_var = tk.BooleanVar(value=app.settings.get("vc_match_pitch", True))
        ctk.CTkCheckBox(k, text="🎯  Match the voice's natural pitch",
                        variable=self.match_var, font=f["body"], text_color=TEXT,
                        command=lambda: save_settings(vc_match_pitch=bool(self.match_var.get()))).pack(anchor="w", pady=2)
        self._knob(k, "match_amt", "🎯  Match amount", 0, 100, 20, 75, lambda v: f"{v:.0f}%")
        self.pass_var = tk.BooleanVar(value=app.settings.get("vc_extra_pass", False))
        ctk.CTkCheckBox(k, text="🔁  Extra pass: even more like the new voice (twice as long; needs a new CONVERT)",
                        variable=self.pass_var, font=f["body"], text_color=TEXT,
                        command=lambda: save_settings(vc_extra_pass=bool(self.pass_var.get()))).pack(anchor="w", pady=2)
        self.style_var = tk.BooleanVar(value=app.settings.get("vc_match_style", False))
        ctk.CTkCheckBox(k, text="🗣  Match the voice's intonation too",
                        variable=self.style_var, font=f["body"], text_color=TEXT,
                        command=lambda: save_settings(vc_match_style=bool(self.style_var.get()))).pack(anchor="w", pady=2)
        ctk.CTkLabel(k, text="Moves the speech to the new voice's usual pitch first (a deep voice stays deep, a high "
                             "voice stays high). Match amount: how far it goes (about 75% sounds most natural; lower it if the voice sounds "
                             "mousey or cartoonish). Body: bigger or smaller without changing the pitch. Intonation: makes the "
                             "pitch move as much as the new voice's does (livelier or flatter).",
                     font=f["small"], text_color=MUTED, justify="left", anchor="w", wraplength=460).pack(fill="x", padx=(28, 0))
        ctk.CTkCheckBox(k, text="🧹  Clean up background noise first (needs a new CONVERT)",
                        variable=self.clean_var, font=f["body"], text_color=TEXT).pack(anchor="w", pady=2)
        krow = ctk.CTkFrame(k, fg_color="transparent")
        krow.pack(anchor="w", pady=(10, 0))
        app.soft_button(krow, "↺  Reset knobs", self.reset_knobs, width=130).pack(side="left", padx=(0, 8))
        app.soft_button(krow, "🧼  Pure (knobs off)", self.pure_knobs, width=150).pack(side="left")
        ctk.CTkLabel(k, text="Pure: hear the voice changer exactly as it came out, no knobs. Then add knobs one at a "
                             "time and keep only the ones that help.", font=f["small"], text_color=MUTED,
                     wraplength=440, justify="left").pack(anchor="w", pady=(4, 0))

        # ---- 3. the voice and output
        r = app.card(right, "3", "New voice", expand=True)
        row = ctk.CTkFrame(r, fg_color="transparent")
        row.pack(fill="x")
        self.voice_var = tk.StringVar()
        self.voice_menu = ctk.CTkOptionMenu(row, variable=self.voice_var, values=["(no voices yet)"], width=240,
                                            height=36, font=f["body"], dropdown_font=f["body"], fg_color=SOFT,
                                            button_color=SOFT_HOVER, button_hover_color=DROP_BORDER,
                                            text_color=TEXT, dynamic_resizing=False)
        self.voice_menu.pack(side="left")
        app.soft_button(row, "▶  Hear it", self.hear, width=100).pack(side="left", padx=8)

        ctk.CTkLabel(r, text="Save as", font=f["small"], text_color=MUTED, anchor="w").pack(fill="x", pady=(14, 2))
        orow = ctk.CTkFrame(r, fg_color="transparent")
        orow.pack(fill="x")
        self.out_var = tk.StringVar(value="Video (MP4)")
        self.out_seg = ctk.CTkSegmentedButton(orow, values=["Video (MP4)", "Audio only"], variable=self.out_var,
                                              command=lambda _v: self._out_changed(), font=f["body"], height=32)
        self.out_seg.pack(side="left")
        self.fmt_var = tk.StringVar(value="MP3")
        self.fmt_seg = ctk.CTkSegmentedButton(orow, values=["MP3", "WAV"], variable=self.fmt_var,
                                              font=f["body"], height=32)
        self.fmt_seg.pack(side="left", padx=10)

        grow = ctk.CTkFrame(r, fg_color="transparent")
        grow.pack(fill="x", pady=(18, 8))
        self.try_btn = ctk.CTkButton(grow, text="▶  Try it\n(a few seconds)", width=140, height=54,
                                     font=f["button"], fg_color=GREEN, hover_color=GREEN_HOVER, corner_radius=14,
                                     command=self.try_it)
        self.try_btn.pack(side="left", padx=(0, 10))
        self.go_btn = ctk.CTkButton(grow, text="🎭   CONVERT", height=54, font=f["speak"], fg_color=ACCENT,
                                    hover_color=ACCENT_HOVER, corner_radius=14, command=self.convert)
        self.go_btn.pack(side="left", fill="x", expand=True)
        self.progress = ctk.CTkProgressBar(r, height=8, corner_radius=4)
        self.progress.set(0)
        self.progress.pack(fill="x")
        self.status = ctk.CTkLabel(r, text="", font=f["body"], text_color=MUTED, anchor="w", justify="left",
                                   wraplength=480)
        self.status.pack(fill="x", pady=(8, 8))
        res = ctk.CTkFrame(r, fg_color="transparent")
        res.pack(fill="x")
        self.apply_btn = app.main_button(res, "🔄  Apply knobs", self.apply_knobs, width=140)
        self.play_btn = app.soft_button(res, "▶  Play", self.play, width=80)
        self.stop_btn = app.soft_button(res, "■  Stop", stop_audio, width=80)
        res2 = ctk.CTkFrame(r, fg_color="transparent")
        self.open_btn = app.soft_button(res2, "🎬  Open video", self.open_result, width=120)
        self.save_btn = app.soft_button(res2, "💾  Save as…", self.save_as, width=110)
        self.ab_btn = app.soft_button(res, "🔁  Before / after", self.compare, width=140)
        for w in (self.apply_btn, self.play_btn, self.stop_btn, self.ab_btn):
            w.pack(side="left", padx=(0, 8))
        res2.pack(fill="x", pady=(8, 0))
        for w in (self.open_btn, self.save_btn):
            w.pack(side="left", padx=(0, 8))
        brow = ctk.CTkFrame(r, fg_color="transparent")
        brow.pack(fill="x", pady=(8, 0))
        app.soft_button(brow, "📂  Open outputs folder", lambda: open_folder(OUTPUT_DIR), width=180).pack(side="left")
        self.batch_btn = app.soft_button(brow, "📚  Batch convert…", self.batch, width=160)
        self.batch_btn.pack(side="left", padx=8)
        self._show_result_buttons()
        self._out_changed()

    def _knob(self, parent, key, label, lo, hi, steps, default, fmt):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=3)
        ctk.CTkLabel(row, text=label, width=140, anchor="w", font=self.f["body"], text_color=TEXT).pack(side="left")
        var = tk.DoubleVar(value=default)
        val = ctk.CTkLabel(row, text=fmt(default), width=70, anchor="e", font=self.f["small"], text_color=MUTED)
        val.pack(side="right")
        ctk.CTkSlider(row, from_=lo, to=hi, number_of_steps=steps, variable=var,
                      command=lambda v: val.configure(text=fmt(v))).pack(side="left", fill="x", expand=True, padx=8)
        self.knobs[key] = (var, default, val, fmt)

    def reset_knobs(self):
        for var, default, val, fmt in self.knobs.values():
            var.set(default)
            val.configure(text=fmt(default))
        self.effect_var.set("Natural")
        self.enhance_var.set(False)
        self.loud_var.set(True)

    def pure_knobs(self):
        """Every sound-shaping knob off (and pitch matching), then apply: the voice changer's own result."""
        for key in ("pitch", "body", "breath", "clarity", "likeness", "crisp", "tone"):
            if key in self.knobs:
                var, default, val, fmt = self.knobs[key]
                var.set(0)
                val.configure(text=fmt(0))
        if "strength" in self.knobs:
            var, default, val, fmt = self.knobs["strength"]
            var.set(100)
            val.configure(text=fmt(100))
        self.match_var.set(False)
        self.style_var.set(False)
        self.effect_var.set("Natural")
        self.enhance_var.set(False)
        if str(self.apply_btn.cget("state")) == "normal":
            self.apply_knobs()

    def opts(self):
        o = {key: float(var.get()) for key, (var, *_rest) in self.knobs.items()}
        o["steps"] = int(round(o.get("steps", 30)))
        o.update(only_speech=bool(self.speech_var.get()), draft=self.quality_var.get().startswith("Draft"), fp16=bool(self.fp16_var.get()),
                 model=self.model_var.get(), singing=bool(self.singing_var.get()), keep_bg=bool(self.bg_var.get()),
                 passes=2 if self.pass_var.get() else 1, people=self.people_opts(self.voice_var.get()), people_n=self._people_n() if self.people else None,
                 match=self.match_var.get(), style=self.style_var.get(), effect=self.effect_var.get(), enhance=self.enhance_var.get(), clean=self.clean_var.get(),
                 even=self.loud_var.get())
        return o

    # ------------------------------------------------------------ state
    def refresh(self):
        voices = Engine.list_voices()
        self.voice_menu.configure(values=voices or ["(no voices yet)"])
        if self.app.engine.ready and self.app.engine.device == "cpu" and not self.result:
            self.set_status("⚠ Mynah is using the processor, not a graphics card, so changing a voice is much slower "
                            "(often 10–20×). If you have an Nvidia card, check that its driver is up to date and restart Mynah.",
                            WARN_TEXT)
        cur = self.app.current_voice()
        if self.voice_var.get() not in voices:
            self.voice_var.set(cur if cur in voices else (voices[0] if voices else "(no voices yet)"))

    def set_status(self, msg, color=MUTED):
        self.status.configure(text=msg, text_color=color)

    def _is_video(self):
        return bool(self.src) and Path(self.src).suffix.lower() in VIDEO_TYPES

    def _out_changed(self):
        video = self._is_video()
        self.out_seg.configure(state="normal" if video else "disabled")
        if not video:
            self.out_var.set("Audio only")
        elif self.src and getattr(self, "_last_src", None) != self.src:
            self.out_var.set("Video (MP4)")
        self._last_src = self.src
        audio_out = self.out_var.get() == "Audio only"
        self.fmt_seg.configure(state="normal" if audio_out else "disabled")

    def _show_result_buttons(self):
        state = "normal" if self.result else "disabled"
        for w in (self.apply_btn, self.play_btn, self.save_btn, self.ab_btn):
            w.configure(state=state)
        is_mp4 = bool(self.result) and Path(self.result[0]).suffix.lower() == ".mp4"
        self.open_btn.configure(state="normal" if is_mp4 else "disabled")

    def set_file(self, path):
        path = Path(path)
        if path.suffix.lower() not in VOICE_SOURCE_TYPES:
            self.set_status("That's not a video or audio file.", WARN_TEXT)
            return
        self.src = str(path)
        self.people, self.people_vars = None, {}
        self._draw_people()
        kind = "🎬 Video" if self._is_video() else "🎵 Audio"
        self.file_lbl.configure(text=f"{kind}:  {path.name}", text_color=TEXT)
        self.drop_title.configure(text="🎬  Drop another clip to swap it" if self.app.dnd else "🎬  Pick a clip")
        self._out_changed()
        self.set_status("Pick the new voice, then press CONVERT.")

    def browse(self):
        f = filedialog.askopenfilename(
            title="Pick a video or audio clip",
            filetypes=[("Video & audio files", " ".join(f"*{t}" for t in VOICE_SOURCE_TYPES)),
                       ("Video files", " ".join(f"*{t}" for t in VIDEO_TYPES)),
                       ("Audio files", " ".join(f"*{t}" for t in AUDIO_TYPES)), ("All files", "*.*")])
        if f:
            self.set_file(f)

    # ------------------------------------------------------------ actions
    def hear(self):
        v = self.voice_var.get()
        if v not in Engine.list_voices():
            return
        if self.app.busy:
            return self.set_status("Mynah is busy — try again in a moment.", WARN_TEXT)

        def done(ok, res):
            if ok:
                play_wav(res)
            else:
                self.set_status(f"❌ {res}", ERR_TEXT)
        run_job(self.app, lambda: self.app.engine.say(v, f"Hi! This is {v}.", "Normal"), done,
                f"Saying hi as {v}…")

    def convert(self):
        if self.app.busy:
            if self.stop_flag is False and getattr(self, "_running", False):
                self.stop_flag = True
                self.set_status("Stopping after this part…", WARN_TEXT)
            else:
                self.set_status("Mynah is busy — try again in a moment.", WARN_TEXT)
            return
        voice = self._ready_to_go()
        if not voice:
            return
        src, kind = self.src, ("video" if self.out_var.get() == "Video (MP4)" else "audio")
        fmt, opts = self.fmt_var.get(), self.opts()
        if opts["model"] == "Seed-VC" and not seedvc_installed():
            if messagebox.askyesno("Seed-VC", "Seed-VC isn't installed yet. Install it now?\n\n"
                                              "A window opens and downloads about 3 GB (5–15 minutes). When it says Done, "
                                              "press CONVERT again.\n\nNo: use the Chatterbox model instead."):
                self.app.launch_installer("install-seedvc.bat")
            return
        self.stop_flag = False
        self._running = True
        eng = self.app.engine

        def say(m):
            self.app.events.put(("call", lambda: self.set_status(m)))

        def done(ok, res):
            self._running = False
            self.go_btn.configure(text="🎭   CONVERT", fg_color=ACCENT, hover_color=ACCENT_HOVER)
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self.progress.set(1 if ok else 0)
            if not ok:
                stopped = res == "Stopped."
                return self.set_status("⏹ Stopped." if stopped else f"❌ {res}", WARN_TEXT if stopped else ERR_TEXT)
            out, preview, notes = res
            self.result = (str(out), str(preview))
            self.result_kind = (kind, fmt)
            self._show_result_buttons()
            extra = f" ({', '.join(notes)})" if notes else ""
            self.set_status(f"✅ Done! Saved as “{Path(out).name}” in your outputs folder{extra}. "
                            "Turn the knobs and press 🔄 Apply knobs to change it.", OK_TEXT)
            self.app.set_status(f"🎭 Voice changed: {Path(out).name}", OK_TEXT)
            play_wav(preview)
        started = run_job(self.app, lambda: eng.convert_media(src, voice, opts, kind, fmt, say,
                                                              lambda: self.stop_flag),
                          done, f"Changing the voice in {Path(src).name}…")
        if started:
            self.result = None
            self._show_result_buttons()
            self.go_btn.configure(text="✖   STOP", fg_color=RED, hover_color=RED_HOVER)
            self.progress.configure(mode="indeterminate")
            self.progress.start()
            self.set_status("Starting… (the first time, the voice changer downloads about 1 GB)")

    def _model_changed(self, m):
        save_settings(vc_model=m)
        seed = m == "Seed-VC"
        desc = VC_MODELS.get(m, "")
        if seed and not seedvc_installed():
            desc = "Not installed yet: it installs when you CONVERT with it (or double-click install-seedvc.bat)."
        self.model_desc.configure(text=desc)
        if seed:
            self.seed_box.pack(fill="x", after=self.model_desc)
        else:
            self.seed_box.pack_forget()

    NEW, KEEP = "→ the new voice", "Keep as is"

    def _draw_people(self):
        for w in self.people_box.winfo_children():
            w.destroy()
        f = self.app.fonts
        if not self.people:
            msg = ("Everyone talking is changed to the new voice. Press 🔍 Find voices to pick who gets changed "
                   "(or give each person their own voice).") if self.src else "Pick a clip first."
            ctk.CTkLabel(self.people_box, text=msg, font=f["small"], text_color=MUTED, justify="left", anchor="w",
                         wraplength=440).pack(fill="x")
            return
        voices = Engine.list_voices()
        for p in self.people:
            pid = str(p["id"])
            var = self.people_vars.get(pid) or tk.StringVar(value=self.NEW)
            self.people_vars[pid] = var
            row = ctk.CTkFrame(self.people_box, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkButton(row, text="▶", width=32, height=28, font=f["small"], fg_color=CARD, hover_color=SOFT_HOVER,
                          text_color=TEXT, command=lambda i=p["id"]: self.hear_person(i)).pack(side="left")
            ctk.CTkLabel(row, text=f"Person {p['id'] + 1}  ·  {p['seconds']:.0f} s ({p['share'] * 100:.0f}%)",
                         font=f["body"], text_color=TEXT, width=170, anchor="w").pack(side="left", padx=8)
            ctk.CTkOptionMenu(row, variable=var, values=[self.NEW, self.KEEP] + voices, width=200, height=28,
                              font=f["small"], dropdown_font=f["small"], dynamic_resizing=False).pack(side="left")
        tip = ("Tip: ▶ hears each person. “Keep as is” leaves them alone; pick a voice to give someone their own."
               if len(self.people) > 1 else "Only one person talks in this clip.")
        ctk.CTkLabel(self.people_box, text=tip, font=f["small"], text_color=MUTED, justify="left", anchor="w",
                     wraplength=440).pack(fill="x", pady=(4, 0))

    def _people_n(self):
        v = self.people_n_var.get()
        return None if v == "Auto" else int(v)

    def find_people(self):
        if not self.src:
            return self.set_status("Pick a clip first.", WARN_TEXT)
        src, n, eng = self.src, self._people_n(), self.app.engine

        def say(m):
            self.app.events.put(("call", lambda: self.set_status(m)))

        def done(ok, res):
            if not ok:
                return self.set_status(f"❌ {res}", ERR_TEXT)
            if src != self.src:
                return
            self.people = res
            self._draw_people()
            self.set_status(f"👥 Found {len(res)} {'person' if len(res) == 1 else 'people'} talking. "
                            "Pick what each one becomes, then CONVERT.", OK_TEXT)
        run_job(self.app, lambda: eng.who_talks(src, skip_music=False, progress=say, people=n, full=True)["speakers"],
                done, "Finding who talks in the clip…")

    def hear_person(self, pid):
        src, n, eng = self.src, self._people_n(), self.app.engine
        run_job(self.app, lambda: eng.speaker_sample(src, pid, skip_music=False, people=n, full=True),
                lambda ok, res: play_wav(res) if ok else self.set_status(f"❌ {res}", ERR_TEXT),
                f"Getting a few seconds of person {pid + 1}…")

    def people_opts(self, voice):
        """None (everyone → the new voice) or {person: voice or "" to keep}."""
        if not self.people:
            return None
        m = {}
        for p in self.people:
            v = self.people_vars.get(str(p["id"]))
            v = v.get() if v else self.NEW
            m[str(p["id"])] = voice if v == self.NEW else ("" if v == self.KEEP else v)
        if all(x == voice for x in m.values()):
            return None
        return m

    def compare(self):
        """▶ The first seconds of the original, then the same seconds in the new voice."""
        if not self.result:
            return
        opts = self.opts()
        eng = self.app.engine

        def done(ok, res):
            if not ok:
                return self.set_status(f"❌ {res}", ERR_TEXT)
            self.set_status("🔁 Playing: before… then after.", OK_TEXT)
            play_wav(res)
        run_job(self.app, lambda: eng.compare_convert(opts), done, "Making a before / after…")

    def batch(self):
        """Convert many clips at once with the same voice and knobs."""
        if getattr(self, "_batching", False):
            self.batch_stop = True
            self.set_status("Stopping after this clip…", WARN_TEXT)
            return
        voice = self.voice_var.get()
        if voice not in Engine.list_voices():
            return self.set_status("Pick the new voice first.", WARN_TEXT)
        types = " ".join(f"*{t}" for t in VOICE_SOURCE_TYPES)
        files = filedialog.askopenfilenames(title="Clips to convert", filetypes=[("Video and audio", types), ("All files", "*.*")])
        if not files:
            return
        kind, fmt, opts = ("video" if self.out_var.get() == "Video (MP4)" else "audio"), self.fmt_var.get(), self.opts()
        opts.update(people=None, people_n=None)   # who's who is found per clip; a batch changes everyone
        eng, files = self.app.engine, list(files)
        self._batching, self.batch_stop = True, False
        self.batch_btn.configure(text="✖  Stop batch")

        def say(m):
            self.app.events.put(("call", lambda: self.set_status(m)))

        def work():
            done_files, failed = [], []
            for i, f in enumerate(files, 1):
                if self.batch_stop:
                    break
                tag = f"[{i} of {len(files)}] {Path(f).name}: "
                try:
                    out, _prev, _notes = eng.convert_media(f, voice, opts, kind, fmt, lambda m, t=tag: say(t + m),
                                                           lambda: self.batch_stop)
                    done_files.append(str(out))
                except InterruptedError:
                    break
                except Exception as e:  # noqa: BLE001
                    traceback.print_exc()
                    failed.append(f"{Path(f).name} ({e})")
            return done_files, failed

        def done(ok, res):
            self._batching = False
            self.batch_btn.configure(text="📚  Batch convert…")
            self.progress.stop(); self.progress.configure(mode="determinate"); self.progress.set(1 if ok else 0)
            if not ok:
                return self.set_status(f"❌ {res}", ERR_TEXT)
            made, failed = res
            msg = f"✅ Batch done: {len(made)} of {len(files)} clips converted into your outputs folder."
            if failed:
                msg += " Couldn't do: " + "; ".join(failed[:3]) + ("…" if len(failed) > 3 else "")
            self.set_status(msg, OK_TEXT if not failed else WARN_TEXT)
            self.app.set_status(f"🎭 Batch: {len(made)} clips re-voiced as {voice}.", OK_TEXT)
        if run_job(self.app, work, done, f"Batch: changing the voice in {len(files)} clips…"):
            self.progress.configure(mode="indeterminate"); self.progress.start()
        else:
            self._batching = False
            self.batch_btn.configure(text="📚  Batch convert…")
            self.set_status("Mynah is busy — try again in a moment.", WARN_TEXT)

    def _ready_to_go(self):
        """The picked voice if a clip and voice are ready, else None (with a message)."""
        if not self.src:
            return self.set_status("Pick a video or audio clip first (step 1).", WARN_TEXT)
        if not Path(self.src).exists():
            return self.set_status("That clip isn't there anymore. Pick it again.", ERR_TEXT)
        voice = self.voice_var.get()
        if voice not in Engine.list_voices():
            return self.set_status("Make a voice first: go Back and drop some audio or video of a voice.",
                                   WARN_TEXT)
        return voice

    def try_it(self):
        if self.app.busy:
            return self.set_status("Mynah is busy — try again in a moment.", WARN_TEXT)
        voice = self._ready_to_go()
        if not voice:
            return
        src, opts, eng = self.src, self.opts(), self.app.engine

        def say(m):
            self.app.events.put(("call", lambda: self.set_status(m)))

        def done(ok, res):
            self.try_btn.configure(state="normal")
            if ok:
                play_wav(res)
                self.set_status("▶ Playing a few seconds. Turn the knobs and try again — it's quick now.", OK_TEXT)
            else:
                self.set_status(f"❌ {res}", ERR_TEXT)
        if run_job(self.app, lambda: eng.preview_convert(src, voice, opts, progress=say), done,
                   "Trying the knobs…"):
            self.try_btn.configure(state="disabled")
            self.set_status("Making a few seconds…")

    def apply_knobs(self):
        if not self.result:
            return
        if self.app.busy:
            return self.set_status("Mynah is busy — try again in a moment.", WARN_TEXT)
        kind, fmt = getattr(self, "result_kind", ("video", "MP3"))
        opts, eng, old = self.opts(), self.app.engine, self.result[0]

        def done(ok, res):
            self.apply_btn.configure(state="normal")
            if not ok:
                return self.set_status(f"❌ {res}", ERR_TEXT)
            out, preview, _ = res
            self.result = (str(out), str(preview))
            self._show_result_buttons()
            self.set_status(f"✅ Updated “{Path(out).name}”.", OK_TEXT)
            play_wav(preview)
        if run_job(self.app, lambda: eng.reapply_convert(opts, kind, fmt, replace=old), done,
                   "Applying the knobs…"):
            self.apply_btn.configure(state="disabled")
            self.set_status("Applying the knobs…")

    def play(self):
        if self.result and Path(self.result[1]).exists():
            play_wav(self.result[1])

    def open_result(self):
        if self.result and Path(self.result[0]).exists():
            open_folder(self.result[0])  # opens the file in its default app

    def save_as(self):
        if not self.result:
            return
        out = Path(self.result[0])
        dest = filedialog.asksaveasfilename(title="Save a copy", initialfile=out.name, defaultextension=out.suffix,
                                            filetypes=[(out.suffix[1:].upper(), f"*{out.suffix}")])
        if dest:
            try:
                shutil.copy(out, dest)
                self.set_status(f"💾 Saved a copy to {dest}", OK_TEXT)
            except OSError as e:
                self.set_status(f"❌ {e}", ERR_TEXT)


def run_job(app, fn, done, busy_msg):
    """Run fn() off the UI thread; done(ok, result) runs back on the UI thread. False if Mynah is busy."""
    if app.busy:
        return False
    app.set_busy(True, busy_msg)
    app.start_spinner()

    def work():
        try:
            res, ok = fn(), True
        except InterruptedError as e:
            res, ok = str(e), False
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            res, ok = str(e), False

        def finish():
            app.stop_spinner()
            app.set_busy(False, "")
            done(ok, res)
        app.events.put(("call", finish))
    threading.Thread(target=work, daemon=True).start()
    return True


def fmt_time(sec):
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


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
        self.body = body
        self.merge_screen = None
        self.convert_screen = None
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

        if not Engine.list_voices() and not self.settings.get("samples_added"):   # a new Mynah: something to try right away
            try:
                Engine.add_samples()
                save_settings(samples_added=True)
            except Exception as e:  # noqa: BLE001
                print(f"[samples] {e}")
        self.refresh_voices()
        self.set_busy(True, "Starting the voice engine… The very first time it downloads a few GB — "
                            "just leave it open.")
        self.progress.configure(mode="indeterminate")
        self.progress.start()
        # Let other apps on this PC (like the Local AI Coding Manager) use these voices.
        self.voice_server = voiceserver.VoiceServer(
            self.engine, updater.local_version(),
            on_request=lambda who, what: self.events.put(("server_request", (who, what))))
        self.voice_server.on_updated = lambda version: self.events.put(("updated", version))   # updated from Mynah Live
        self.server_on = False
        self.run_bg(self._start_server_and_engine)
        self.after(100, self.poll)
        self.after(1500, self.check_updates)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ============================================================ layout helpers
    def card(self, parent, icon, title, hint=None, expand=False, wrap=560):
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
                         anchor="w", wraplength=wrap).pack(fill="x", padx=18, pady=(4, 0))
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

        # The big things Mynah does, always one click away.
        nav = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16, border_width=1, border_color=CARD_BORDER)
        nav.pack(fill="x", padx=22, pady=(12, 0))
        inner = ctk.CTkFrame(nav, fg_color="transparent")
        inner.pack(fill="x", padx=8, pady=8)
        self.nav_btns = {}
        items = [("speak", "🔊  Speak", "Make a voice say anything", self.close_screen),
                 ("merge", "🧬  Merge voices", "Blend voices, or build one from clean parts", self.open_merge),
                 ("convert", "🎭  Voice changer", "Re-voice a video or audio clip", self.open_convert),
                 ("board", "🎛  Sound board  ↗", "Grunts, laughs, yells… with effects", self.open_board),
                 ("live", "🎙  Live mic  ↗", "Talk live in another voice, also in calls", lambda: self.open_board(live=True))]
        for i, (key, text, tip, cmd) in enumerate(items):
            inner.grid_columnconfigure(i, weight=1, uniform="nav")
            cell = ctk.CTkFrame(inner, fg_color="transparent")
            cell.grid(row=0, column=i, sticky="ew", padx=4)
            b = ctk.CTkButton(cell, text=text, command=cmd, height=46, corner_radius=12, font=self.fonts["h2"],
                              fg_color=SOFT, hover_color=SOFT_HOVER, text_color=TEXT)
            b.pack(fill="x")
            ctk.CTkLabel(cell, text=tip, font=self.fonts["small"], text_color=MUTED).pack(pady=(3, 0))
            self.nav_btns[key] = b
        self.after(10, lambda: self._nav_set("speak"))

        self.header_anchor = nav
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
        self.soft_button(row, "🔍", self.check_quality, width=40).pack(side="left", padx=(0, 8))
        self.soft_button(row, "📝", self.edit_transcript, width=40).pack(side="left")
        self.soft_button(row, "🗑", self.delete_voice, width=40).pack(side="left")

        self.drop_zone = ctk.CTkFrame(b, fg_color=DROP_BG, border_color=DROP_BORDER, border_width=2,
                                      corner_radius=14)
        self.drop_zone.pack(fill="x", pady=(12, 0))
        self.drop_title = ctk.CTkLabel(self.drop_zone, text="🎵  Drop audio or video files here to make a new voice",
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
        self.soft_button(btns, "🎁  Sample voices", self.add_samples, width=140).pack(side="left", padx=5)
        if not self.dnd:
            self.drop_title.configure(text="🎵  Make a new voice")

        self.clean_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(b, text="🧹  Clean up background noise (recommended)", variable=self.clean_var,
                        font=self.fonts["body"], text_color=TEXT).pack(anchor="w", pady=(10, 0))
        self.quality_var = tk.BooleanVar(value=self.settings.get("check_quality", True))
        ctk.CTkCheckBox(b, text="🔍  Check the quality of new voices (and tips if it could be better)",
                        variable=self.quality_var, font=self.fonts["body"], text_color=TEXT,
                        command=lambda: (self.settings.__setitem__("check_quality", bool(self.quality_var.get())),
                                         save_settings(check_quality=bool(self.quality_var.get())))).pack(anchor="w", pady=(4, 0))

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
        self.drop_title.configure(text="🎵  Drop audio or video files here to make a new voice")
        return event.action

    def on_drop(self, event):
        self.on_drag_leave(event)
        now = time.time()
        if event.data == self._last_drop[1] and now - self._last_drop[0] < 1.0:
            return event.action  # same drop reported by a parent widget too
        self._last_drop = (now, event.data)
        paths = [Path(p) for p in split_drop(self, event.data)]
        if self.convert_open():  # voice changer: the dropped clip is the one to convert
            media = [p for p in paths if p.suffix.lower() in VOICE_SOURCE_TYPES]
            if media:
                self.convert_screen.set_file(media[0])
            else:
                self.convert_screen.set_status("Drop a video or audio clip.", WARN_TEXT)
            return event.action
        if self.merge_open():  # merge screen: files become sources to combine
            media = [str(p) for p in paths if p.suffix.lower() in VOICE_SOURCE_TYPES]
            if media:
                self.merge_screen.show_tab("Combine clean parts")
                self.merge_screen.add_sources(media)
            return event.action
        audio = [str(p) for p in paths if p.suffix.lower() in VOICE_SOURCE_TYPES]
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
            messagebox.showinfo("Mynah", "Drop audio or video files (wav, mp3, m4a, mp4, mov, mkv…) to make a voice, "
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
        if what == "adding sample voices":   # from the Live mic window
            self.refresh_voices()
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

    def merge_open(self):
        return self.merge_screen is not None and self.merge_screen.winfo_ismapped()

    def convert_open(self):
        return self.convert_screen is not None and self.convert_screen.winfo_ismapped()

    def _drop_targets(self, *widgets):
        if not self.dnd:
            return
        for w in widgets:
            try:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self.on_drop)
            except Exception as e:  # noqa: BLE001
                print(f"[dnd] couldn't register {w}: {e}")

    def _nav_set(self, key):
        for k, b in getattr(self, "nav_btns", {}).items():
            on = k == key
            b.configure(fg_color=ACCENT if on else SOFT, hover_color=ACCENT_HOVER if on else SOFT_HOVER,
                        text_color="white" if on else TEXT)

    def open_board(self, live=False):
        """The Sound board: a window of its own (a web page served by the voice server)."""
        if not getattr(self, "server_on", False) and not self.voice_server_answers():
            messagebox.showinfo("Mynah", "The Sound board needs Mynah's voice server, which is still starting. "
                                         "Try again in a few seconds.")
            return
        voiceserver.open_window("#live" if live else "", "1440,920")
        self.set_status("🎛 The Sound board opened in its own window (keep Mynah open while you use it).", MUTED)

    def voice_server_answers(self):
        import urllib.request
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{voiceserver.PORT}/api/status", headers={"X-Mynah-Client": "Mynah"})
            with urllib.request.urlopen(req, timeout=1.5) as r:  # noqa: S310
                return r.status == 200
        except Exception:  # noqa: BLE001
            return False

    def _show_screen(self, screen):
        """Swap the main view for another screen (Back / Esc returns)."""
        self._nav_set("merge" if screen is self.merge_screen else "convert")
        for other in (self.merge_screen, self.convert_screen):
            if other is not None and other is not screen:
                other.pack_forget()
        self.body.pack_forget()
        screen.pack(fill="both", expand=True, padx=16, pady=(6, 16))
        self.bind("<Escape>", lambda _e: self.close_screen())

    def close_screen(self):
        for screen in (self.merge_screen, self.convert_screen):
            if screen is not None:
                screen.pack_forget()
        self.unbind("<Escape>")
        self.body.pack(fill="both", expand=True, padx=16, pady=(6, 16))
        self._nav_set("speak")

    close_merge = close_screen

    def open_merge(self, tab=None):
        if self.merge_screen is None:
            self.merge_screen = MergeScreen(self)
            self._drop_targets(self.merge_screen, self.merge_screen.src_box, self.merge_screen.voice_box)
        self.merge_screen.refresh()
        if tab:
            self.merge_screen.show_tab(tab)
        self._show_screen(self.merge_screen)

    def open_convert(self):
        if self.convert_screen is None:
            self.convert_screen = ConvertScreen(self)
            cs = self.convert_screen
            self._drop_targets(cs, cs.drop, cs.drop_title, cs.drop_sub)
        self.convert_screen.refresh()
        self._show_screen(self.convert_screen)
        # load the voice changer now, so the first CONVERT doesn't wait for it
        if self.engine.ready and not self.busy and not getattr(self, "_vc_warmed", False):
            self._vc_warmed = True
            threading.Thread(target=self.engine.vc_warm, args=(self.convert_screen.model_var.get(),), daemon=True).start()

    def on_call(self, fn):
        fn()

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
            title="Pick audio or video files of ONE person talking",
            filetypes=[("Audio & video files", " ".join(f"*{t}" for t in VOICE_SOURCE_TYPES)),
                       ("Audio files", " ".join(f"*{t}" for t in AUDIO_TYPES)),
                       ("Video files", " ".join(f"*{t}" for t in VIDEO_TYPES)), ("All files", "*.*")])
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
        say = lambda m: self.events.put(("status", m))  # noqa: E731
        if len(files) == 1 and not (extra or {}).get("recorded"):
            try:  # more than one person talking? let them pick who
                info = self.engine.who_talks(files[0], progress=say)
                if len(info["speakers"]) > 1:
                    self.events.put(("many_people", (name, files[0], clean)))
                    return
            except Exception:  # noqa: BLE001 - fall back to the usual way
                traceback.print_exc()
        result = self.engine.create_voice(name, files, clean=clean, extra_info=extra, progress=say)
        q = None
        if self.settings.get("check_quality", True):
            try:
                say("Checking the voice's quality…")
                q = Engine.voice_quality(result[0])
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self.events.put(("voice_made", (*result, q)))

    def on_many_people(self, data):
        name, path, clean = data
        self.stop_spinner()
        self.set_busy(False, "")
        self.open_merge()
        self.merge_screen.start_with(path, name, clean)

    def on_voice_made(self, result):
        name, secs, notes = result[:3]
        q = result[3] if len(result) > 3 else None
        self.stop_spinner()
        self.set_busy(False)
        self.refresh_voices(select=name)
        tip = "  Tip: a bit more audio (10–20 s) usually sounds better." if secs < 6 else ""
        extra = f" — {', '.join(notes)}" if notes else ""
        self.set_status(f"✅ Voice “{name}” saved ({secs:.0f} s of audio{extra}).{tip}  Click ▶ Hear it to check."
                        + (f"  Quality: {'★' * q['score']}{'☆' * (5 - q['score'])}" if q else ""), OK_TEXT)
        if q and q["score"] <= 3 and q["issues"]:
            self.after(300, lambda: self.show_quality(name, q))

    def show_quality(self, name, q):
        stars = "★" * q["score"] + "☆" * (5 - q["score"])
        lines = [f"Voice quality: {stars}  ({q['score']} of 5)", ""]
        if q["good"]:
            lines.append("Good: " + ", ".join(q["good"]) + ".")
        if q["issues"]:
            lines += ["", "Could be better:"] + [f"•  {i}" for i in q["issues"]]
            lines += ["", "A better clip makes every line sound better. You can make the voice again from another "
                          "recording, or use 🧬 Merge → Combine clean parts to pick the best bits of several."]
        else:
            lines.append("This is a great clip for a voice.")
        messagebox.showinfo(f"Mynah: {name}", "\n".join(lines))

    def check_quality(self):
        v = self.current_voice()
        if not v:
            messagebox.showinfo("Mynah", "Pick a voice first.")
            return
        if self.engine.is_merged(v):
            messagebox.showinfo("Mynah", f"“{v}” is a merged voice: check the voices it's made from instead.")
            return
        try:
            self.show_quality(v, Engine.voice_quality(v))
        except Exception as e:  # noqa: BLE001
            messagebox.showinfo("Mynah", f"Couldn't check it: {e}")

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
            messagebox.showinfo("Mynah", "Make a voice first — drop audio or video files in step 1, or Record.")

    def add_samples(self):
        """Add the sample voices that come with Mynah (any you deleted come back too)."""
        try:
            added = Engine.add_samples()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Sample voices", f"Couldn't add them.\n\n{e}")
            return
        if not added:
            messagebox.showinfo("Sample voices", "You already have all the sample voices. They're in the voice menu.")
            return
        self.refresh_voices(select=added[0])
        self.set_status(f"🎁 Added {len(added)} sample voice{'s' if len(added) > 1 else ''}. Pick one in step 1 and press ▶ Hear it.", OK_TEXT)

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
            messagebox.showinfo("Mynah", "Step 1 first: drop some audio or video files of a voice, or click Record.")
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
