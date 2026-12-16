"""Mynah classic window (fallback if the modern window cannot start).

Step 1: pick a voice (or make one from audio or video files)
Step 2: type what it should say
Step 3: press SPEAK
"""

import os
import queue
import shutil
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import numpy as np

import audiofx
import updater
from engine import AUDIO_TYPES, VIDEO_TYPES, VOICE_SOURCE_TYPES, OUTPUT_DIR, STYLES, TEMP_DIR, Engine, convert_audio

BG = "#f4f5f7"
CARD = "#ffffff"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
GREEN = "#16a34a"
TEXT = "#111827"
MUTED = "#6b7280"
FONT = ("Segoe UI", 11)
FONT_BIG = ("Segoe UI", 13, "bold")
FONT_TITLE = ("Segoe UI", 20, "bold")


# ------------------------------------------------------------------ audio playback
def play_wav(path):
    if sys.platform.startswith("win"):
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    elif sys.platform == "darwin":
        subprocess.Popen(["afplay", str(path)])
    else:
        for player in ("paplay", "aplay", "ffplay"):
            if shutil.which(player):
                args = [player, str(path)] + (["-nodisp", "-autoexit"] if player == "ffplay" else [])
                subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return


def stop_audio():
    if sys.platform.startswith("win"):
        import winsound
        winsound.PlaySound(None, 0)


def open_folder(path):
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ------------------------------------------------------------------ widgets
def big_button(parent, text, command, color=ACCENT, hover=ACCENT_DARK, font=FONT_BIG, **kw):
    kw.setdefault("padx", 16)
    kw.setdefault("pady", 8)
    b = tk.Button(parent, text=text, command=command, bg=color, fg="white",
                  activebackground=hover, activeforeground="white", relief="flat",
                  font=font, cursor="hand2", bd=0, **kw)
    b.base = color
    b.bind("<Enter>", lambda e: b.config(bg=hover) if str(b["state"]) != "disabled" and b.base == color else None)
    b.bind("<Leave>", lambda e: b.config(bg=b.base))
    return b


def small_button(parent, text, command):
    return tk.Button(parent, text=text, command=command, bg="#e5e7eb", fg=TEXT,
                     activebackground="#d1d5db", relief="flat", font=FONT,
                     cursor="hand2", bd=0, padx=12, pady=5)


def card(parent, step, title, hint):
    outer = tk.Frame(parent, bg=CARD, highlightbackground="#e5e7eb", highlightthickness=1)
    outer.pack(fill="x", padx=10, pady=7)
    head = tk.Frame(outer, bg=CARD)
    head.pack(fill="x", padx=16, pady=(12, 2))
    tk.Label(head, text=f" {step} ", bg=ACCENT, fg="white", font=("Segoe UI", 12, "bold")).pack(side="left")
    tk.Label(head, text=f"  {title}", bg=CARD, fg=TEXT, font=FONT_BIG).pack(side="left")
    tk.Label(outer, text=hint, bg=CARD, fg=MUTED, font=("Segoe UI", 10), justify="left",
             wraplength=470).pack(anchor="w", padx=16)
    body = tk.Frame(outer, bg=CARD)
    body.pack(fill="x", padx=16, pady=(8, 14))
    return body


# ------------------------------------------------------------------ mic recorder
READ_ALOUD = ("The morning sun rose slowly over the quiet town. I grabbed a cup of coffee, "
              "checked the weather, and decided it was a perfect day for a long walk. "
              "Honestly, there's nothing better than fresh air and a good playlist. "
              "Do you ever feel like the best ideas show up when you're not even trying?")
REC_SR = 24000
REC_MAX = 30


class RecordDialog(tk.Toplevel):
    """Small window: read the text out loud, press Start, then Stop, then Use this."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Record a voice")
        self.configure(bg=CARD)
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        self.stream = None
        self.frames = []
        self.level = 0.0
        self.seconds = 0.0
        self.recorded = None

        tk.Label(self, text="🎤  Record a voice", bg=CARD, fg=TEXT, font=FONT_BIG).pack(anchor="w", padx=20, pady=(16, 4))
        tk.Label(self, text="Press Start, then read this out loud in a normal voice (about 15 seconds). "
                            "A quiet room works best.", bg=CARD, fg=MUTED, font=("Segoe UI", 10),
                 wraplength=520, justify="left").pack(anchor="w", padx=20)
        tk.Label(self, text=READ_ALOUD, bg="#eef2ff", fg=TEXT, font=("Segoe UI", 13), wraplength=500,
                 justify="left", padx=14, pady=12).pack(fill="x", padx=20, pady=10)

        self.timer = tk.Label(self, text="0.0 s", bg=CARD, fg=TEXT, font=("Segoe UI", 18, "bold"))
        self.timer.pack()
        self.meter = ttk.Progressbar(self, style="green.Horizontal.TProgressbar", maximum=1.0, length=480)
        self.meter.pack(pady=(4, 2))
        self.hint = tk.Label(self, text="Mic level (should bounce while you talk)", bg=CARD, fg=MUTED,
                             font=("Segoe UI", 9))
        self.hint.pack()

        row = tk.Frame(self, bg=CARD)
        row.pack(pady=14)
        self.rec_btn = big_button(row, "●  Start recording", self.toggle, color="#dc2626", hover="#b91c1c")
        self.rec_btn.pack(side="left", padx=4)
        self.listen_btn = small_button(row, "▶ Listen", self.listen)
        self.listen_btn.pack(side="left", padx=4)
        self.use_btn = big_button(row, "✓  Use this", self.use, color=GREEN, hover="#15803d")
        self.use_btn.pack(side="left", padx=4)
        small_button(row, "Cancel", self.cancel).pack(side="left", padx=4)
        self.listen_btn.config(state="disabled")
        self.use_btn.config(state="disabled")

        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.grab_set()

    def _callback(self, indata, frames, time_info, status):  # runs on audio thread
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
            messagebox.showerror("Microphone", f"Couldn't use your microphone.\n\nCheck it's plugged in and that "
                                 f"Windows lets apps use the mic (Settings > Privacy > Microphone).\n\n{e}",
                                 parent=self)
            return
        self.rec_btn.base = "#374151"
        self.rec_btn.config(text="■  Stop", bg="#374151")
        self.listen_btn.config(state="disabled")
        self.use_btn.config(state="disabled")
        self._tick()

    def _tick(self):
        if self.stream is None:
            return
        self.seconds = sum(len(f) for f in self.frames) / REC_SR
        self.timer.config(text=f"{self.seconds:.1f} s", fg=GREEN if self.seconds >= 10 else TEXT)
        self.meter.config(value=min(self.level * 2.5, 1.0))
        if self.seconds >= REC_MAX:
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
        self.rec_btn.base = "#dc2626"
        self.rec_btn.config(text="●  Record again", bg="#dc2626")
        self.meter.config(value=0)
        if not self.frames:
            return
        import soundfile as sf
        data = np.concatenate(self.frames)[:, 0]
        self.recorded = TEMP_DIR / "recording.wav"
        sf.write(self.recorded, data, REC_SR)
        secs = len(data) / REC_SR
        self.listen_btn.config(state="normal")
        self.use_btn.config(state="normal")
        if float(np.abs(data).max()) < 0.02:
            self.hint.config(text="⚠ That was almost silent — is the right mic selected in Windows?", fg="#b45309")
        elif secs < 6:
            self.hint.config(text="⚠ A bit short — 10–20 seconds sounds better. You can record again.", fg="#b45309")
        else:
            self.hint.config(text="👍 Sounds good! Click Listen to check, then Use this.", fg=GREEN)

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


# ------------------------------------------------------------------ app
class App:
    def __init__(self, root):
        self.root = root
        self.engine = Engine()
        self.events = queue.Queue()
        self.busy = False
        self.stop_flag = False
        self.last_output = None
        self.last_name = "speech"
        self.take = None

        root.title(f"Mynah  v{updater.local_version()}")
        root.configure(bg=BG)
        root.geometry("1140x800")
        root.minsize(1000, 740)

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TCombobox", padding=6)
        style.configure("green.Horizontal.TProgressbar", troughcolor="#e5e7eb",
                        background=GREEN, bordercolor="#e5e7eb", lightcolor=GREEN, darkcolor=GREEN)

        tk.Label(root, text="🐦  Mynah", bg=BG, fg=TEXT, font=FONT_TITLE).pack(anchor="w", padx=20, pady=(16, 0))
        sub = tk.Frame(root, bg=BG)
        sub.pack(fill="x", padx=20)
        tk.Label(sub, text="Make any voice say anything. Everything stays on your computer.",
                 bg=BG, fg=MUTED, font=FONT).pack(side="left")
        self.check_link = tk.Label(sub, text="Check for updates", bg=BG, fg=ACCENT, cursor="hand2",
                                   font=("Segoe UI", 10, "underline"))
        self.check_link.pack(side="right")
        self.check_link.bind("<Button-1>", lambda e: self.check_updates(manual=True))

        # update banner (hidden until an update is found)
        self.update_bar = tk.Frame(root, bg="#fef3c7", highlightbackground="#f59e0b", highlightthickness=1)
        self.update_label = tk.Label(self.update_bar, text="", bg="#fef3c7", fg="#92400e", font=FONT)
        self.update_label.pack(side="left", padx=12, pady=8)
        self.update_btn = big_button(self.update_bar, "⬇  Update now", self.do_update, color="#d97706",
                                     hover="#b45309", font=("Segoe UI", 10, "bold"), pady=4)
        self.update_btn.pack(side="right", padx=10, pady=6)
        self.update_info = None

        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=BG, width=470)
        right.pack(side="left", fill="both", expand=True)

        # ---- step 1: voice
        b1 = card(left, 1, "Choose a voice",
                  "No voice yet? Click “Record” and read a few lines into your mic, or “From files” to use "
                  "audio of one person talking. Long videos or podcasts are fine — Mynah picks the clearest part.")
        row = tk.Frame(b1, bg=CARD)
        row.pack(fill="x")
        self.voice_var = tk.StringVar()
        self.voice_box = ttk.Combobox(row, textvariable=self.voice_var, state="readonly",
                                      font=FONT, width=14)
        self.voice_box.pack(side="left", padx=(0, 8))
        self.rec_btn = big_button(row, "🎤 Record", self.record_voice, color=GREEN, hover="#15803d",
                                  font=("Segoe UI", 11, "bold"))
        self.rec_btn.pack(side="left", padx=(0, 6))
        self.new_btn = big_button(row, "📁 From files", self.new_voice, color=GREEN, hover="#15803d",
                                  font=("Segoe UI", 11, "bold"))
        self.new_btn.pack(side="left", padx=(0, 8))
        small_button(row, "▶ Hear it", self.hear_voice).pack(side="left", padx=(0, 6))
        small_button(row, "🗑", self.delete_voice).pack(side="left")
        self.clean_var = tk.BooleanVar(value=True)
        tk.Checkbutton(b1, text="🧹 Clean up background noise in new voices (recommended)", variable=self.clean_var,
                       bg=CARD, fg=TEXT, activebackground=CARD, font=FONT, anchor="w").pack(fill="x", pady=(8, 0))

        # ---- step 2: text
        b2 = card(left, 2, "Type what it should say",
                  "Any length. Want a conversation? Start lines with a voice name in brackets, like "
                  "[Mike] Hi there!  — the “Add speaker” button types it for you.")
        self.text = tk.Text(b2, height=7, font=("Segoe UI", 12), wrap="word", relief="solid", bd=1,
                            highlightthickness=0, padx=8, pady=6)
        self.text.pack(fill="x")
        self.text.insert("1.0", "Hello! This is my cloned voice. Pretty cool, right?")
        srow = tk.Frame(b2, bg=CARD)
        srow.pack(fill="x", pady=(8, 0))
        tk.Label(srow, text="Speaking style:", bg=CARD, fg=TEXT, font=FONT).pack(side="left")
        self.style_var = tk.StringVar(value="Normal")
        ttk.Combobox(srow, textvariable=self.style_var, values=list(STYLES), state="readonly",
                     font=FONT, width=16).pack(side="left", padx=8)
        small_button(srow, "👥 Add speaker", self.add_speaker).pack(side="right")

        # ---- step 3: speak
        b3 = card(left, 3, "Press Speak", "The result plays automatically and is saved for you.")
        self.speak_btn = big_button(b3, "🔊   SPEAK", self.speak, font=("Segoe UI", 16, "bold"), pady=12)
        self.speak_btn.pack(fill="x")
        self.progress = ttk.Progressbar(b3, style="green.Horizontal.TProgressbar", mode="determinate")
        self.progress.pack(fill="x", pady=(10, 4))
        self.status = tk.Label(b3, text="", bg=CARD, fg=MUTED, font=FONT, anchor="w", justify="left",
                               wraplength=480)
        self.status.pack(fill="x")
        out_row = tk.Frame(b3, bg=CARD)
        out_row.pack(fill="x", pady=(8, 0))
        self.play_btn = small_button(out_row, "▶ Play again", self.play_last)
        self.play_btn.pack(side="left", padx=(0, 6))
        small_button(out_row, "■ Stop", stop_audio).pack(side="left", padx=(0, 6))
        self.save_btn = small_button(out_row, "💾 Save as…", self.save_as)
        self.save_btn.pack(side="left", padx=(0, 6))
        small_button(out_row, "📂 Open folder", lambda: open_folder(OUTPUT_DIR)).pack(side="left")
        tk.Label(out_row, text="File type:", bg=CARD, fg=TEXT, font=FONT).pack(side="left", padx=(14, 4))
        self.fmt_var = tk.StringVar(value="MP3")
        ttk.Combobox(out_row, textvariable=self.fmt_var, values=["MP3", "WAV"], state="readonly",
                     font=FONT, width=5).pack(side="left")

        # ---- sound
        b4 = card(right, "♪", "Sound", "Change these any time — “Apply to last result” updates it "
                                         "without making the voice again.")
        g = tk.Frame(b4, bg=CARD)
        g.pack(fill="x")
        tk.Label(g, text="Effect:", bg=CARD, fg=TEXT, font=FONT).grid(row=0, column=0, sticky="w")
        self.preset_var = tk.StringVar(value="Natural")
        ttk.Combobox(g, textvariable=self.preset_var, values=audiofx.PRESETS, state="readonly",
                     font=FONT, width=14).grid(row=0, column=1, sticky="w", padx=8, pady=3)
        tk.Label(g, text="Speed:", bg=CARD, fg=TEXT, font=FONT).grid(row=1, column=0, sticky="w")
        self.speed_var = tk.DoubleVar(value=1.0)
        tk.Scale(g, variable=self.speed_var, from_=0.75, to=1.25, resolution=0.05, orient="horizontal",
                 length=260, bg=CARD, highlightthickness=0, troughcolor="#e5e7eb", font=("Segoe UI", 9)
                 ).grid(row=1, column=1, sticky="w", padx=8)
        tk.Label(g, text="slower ← → faster", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).grid(row=1, column=2, sticky="w")
        tk.Label(g, text="Pitch:", bg=CARD, fg=TEXT, font=FONT).grid(row=2, column=0, sticky="w")
        self.pitch_var = tk.DoubleVar(value=0.0)
        tk.Scale(g, variable=self.pitch_var, from_=-6, to=6, resolution=0.5, orient="horizontal",
                 length=260, bg=CARD, highlightthickness=0, troughcolor="#e5e7eb", font=("Segoe UI", 9)
                 ).grid(row=2, column=1, sticky="w", padx=8)
        tk.Label(g, text="deeper ← → higher", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).grid(row=2, column=2, sticky="w")
        self.enh_var = tk.BooleanVar(value=False)
        enh_kind = "AI" if audiofx.ai_enhance_available() else "built-in"
        tk.Checkbutton(b4, text=f"✨ Enhance — clearer, fuller sound ({enh_kind})", variable=self.enh_var,
                       bg=CARD, fg=TEXT, activebackground=CARD, font=FONT, anchor="w").pack(fill="x", pady=(6, 0))
        self.loud_var = tk.BooleanVar(value=True)
        tk.Checkbutton(b4, text="📺 YouTube loudness — even volume, never too quiet or distorted",
                       variable=self.loud_var, bg=CARD, fg=TEXT, activebackground=CARD, font=FONT,
                       anchor="w").pack(fill="x")
        frow = tk.Frame(b4, bg=CARD)
        frow.pack(fill="x", pady=(8, 0))
        big_button(frow, "🔄 Apply to last result", self.apply_fx, font=("Segoe UI", 10, "bold"),
                   pady=4).pack(side="left")
        small_button(frow, "Reset", self.reset_fx).pack(side="left", padx=8)

        # ---- lines
        b5 = card(right, "✎", "Fix a line", "Something sound off? Click the line, then Redo (every try is "
                                             "a bit different) or Change words.")
        lf = tk.Frame(b5, bg=CARD)
        lf.pack(fill="both", expand=True)
        self.lines_box = tk.Listbox(lf, height=9, font=("Segoe UI", 10), activestyle="none", relief="solid",
                                    bd=1, highlightthickness=0, selectbackground=ACCENT, exportselection=False)
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.lines_box.yview)
        self.lines_box.config(yscrollcommand=sb.set)
        self.lines_box.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.lines_box.insert("end", "  (your lines show up here after you press SPEAK)")
        self.lines_box.bind("<Double-Button-1>", lambda e: self.play_line())
        lrow = tk.Frame(b5, bg=CARD)
        lrow.pack(fill="x", pady=(8, 0))
        small_button(lrow, "▶ Play line", self.play_line).pack(side="left", padx=(0, 6))
        big_button(lrow, "↻ Redo line", self.redo_line, color=GREEN, hover="#15803d",
                   font=("Segoe UI", 10, "bold"), pady=4).pack(side="left", padx=(0, 6))
        small_button(lrow, "✎ Change words", self.edit_line).pack(side="left")

        self.refresh_voices()
        self.set_busy(True, "Starting the voice engine… (the very first time it downloads a few GB — "
                            "this can take a while, just leave it open)")
        self.progress.config(mode="indeterminate")
        self.progress.start(12)
        self.run_bg(self._load_engine)
        root.after(100, self.poll)
        root.after(1500, self.check_updates)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ helpers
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
        self.root.after(100, self.poll)

    def set_busy(self, busy, msg=None, stoppable=False):
        self.busy = busy
        self.new_btn.config(state="disabled" if busy else "normal")
        self.rec_btn.config(state="disabled" if busy else "normal")
        if busy and stoppable:
            self.speak_btn.base = "#dc2626"
            self.speak_btn.config(state="normal", text="✖   STOP", bg="#dc2626", command=self.request_stop)
        elif busy:
            self.speak_btn.base = "#9ca3af"
            self.speak_btn.config(state="disabled", text="⏳  Please wait…", bg="#9ca3af")
        else:
            self.speak_btn.base = ACCENT
            self.speak_btn.config(state="normal", text="🔊   SPEAK", bg=ACCENT, command=self.speak)
        if msg is not None:
            self.status.config(text=msg, fg=MUTED)

    def refresh_voices(self, select=None):
        voices = Engine.list_voices()
        self.voice_box.config(values=voices)
        if select and select in voices:
            self.voice_var.set(select)
        elif self.voice_var.get() not in voices:
            self.voice_var.set(voices[0] if voices else "")
        if not voices:
            self.voice_box.set("(no voices yet)")

    # ------------------------------------------------------------ engine load
    def _load_engine(self):
        try:
            device = self.engine.load()
        except ImportError as e:
            raise RuntimeError(f"Setup isn't finished ({e}).\n\nClose this window and double-click "
                               "setup.bat, then start Mynah again.") from e
        self.events.put(("loaded", device))

    def on_loaded(self, device):
        self.progress.stop()
        self.progress.config(mode="determinate", value=0)
        self.set_busy(False)
        if device == "cuda":
            self.status.config(text="✅ Ready! (using your graphics card)", fg=GREEN)
        else:
            self.status.config(text="✅ Ready — but running on the CPU, so it will be slow. "
                                    "Updating your NVIDIA driver and re-running Setup may fix that.", fg="#b45309")

    def on_error(self, msg):
        self.progress.stop()
        self.progress.config(mode="determinate", value=0)
        self.set_busy(False)
        self.status.config(text=f"❌ {msg}", fg="#dc2626")
        messagebox.showerror("Mynah", msg)

    # ------------------------------------------------------------ updates
    def check_updates(self, manual=False):
        if manual:
            self.check_link.config(text="Checking…")

        def work():
            try:
                info = updater.check()
            except Exception as e:  # noqa: BLE001
                info = {"error": str(e)}
            self.events.put(("update_info", (info, manual)))
        threading.Thread(target=work, daemon=True).start()

    def on_update_info(self, data):
        info, manual = data
        self.check_link.config(text="Check for updates")
        if "error" in info:
            if manual:
                messagebox.showwarning("Mynah", f"Couldn't check for updates (are you online?)\n\n{info['error']}")
            return
        if info["available"]:
            self.update_info = info
            self.update_label.config(text=f"✨ A new version is available: {info['latest']}  (you have {info['current']})")
            self.update_bar.pack(fill="x", padx=20, pady=(8, 0), after=self.check_link.master)
        elif manual:
            messagebox.showinfo("Mynah", f"You're up to date! (version {info['current']})")

    def do_update(self):
        info = self.update_info or {}
        notes = info.get("notes", "")
        msg = f"Update Mynah to version {info.get('latest', '?')}?\n\nYour voices and saved audio are kept."
        if notes:
            msg += f"\n\nWhat's new:\n{notes[:800]}"
        if self.busy:
            messagebox.showinfo("Mynah", "Wait until it finishes speaking, then update.")
            return
        if not messagebox.askyesno("Update Mynah", msg):
            return
        self.update_btn.config(state="disabled", text="Updating…")

        def work():
            try:
                new = updater.apply_update(progress=lambda m: self.events.put(("update_progress", m)))
                self.events.put(("updated", new))
            except Exception as e:  # noqa: BLE001
                self.events.put(("update_failed", str(e)))
        threading.Thread(target=work, daemon=True).start()

    def on_update_progress(self, msg):
        self.update_label.config(text=msg)

    def on_update_failed(self, err):
        self.update_btn.config(state="normal", text="⬇  Update now")
        messagebox.showerror("Mynah", f"The update didn't work. Try again later, or run update.bat.\n\n{err}")

    def on_updated(self, version):
        self.update_label.config(text=f"✅ Updated to {version}!")
        if messagebox.askyesno("Mynah", f"Updated to version {version}.\n\nRestart Mynah now to use it?"):
            self.restart()

    def restart(self):
        stop_audio()
        launcher = updater.APP_DIR / "Start Mynah.bat"
        if sys.platform.startswith("win") and launcher.exists():
            subprocess.Popen(["cmd", "/c", str(launcher)], cwd=str(updater.APP_DIR),
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        else:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=str(updater.APP_DIR))
        self.root.destroy()
        os._exit(0)

    # ------------------------------------------------------------ voices
    def new_voice(self):
        files = filedialog.askopenfilenames(
            title="Pick audio or video files of ONE person talking",
            filetypes=[("Audio & video files", " ".join(f"*{t}" for t in VOICE_SOURCE_TYPES)),
                       ("Audio files", " ".join(f"*{t}" for t in AUDIO_TYPES)),
                       ("Video files", " ".join(f"*{t}" for t in VIDEO_TYPES)), ("All files", "*.*")])
        if not files:
            return
        self._name_and_make(list(files), Path(files[0]).stem.replace("_", " ")[:30])

    def record_voice(self):
        d = RecordDialog(self.root)
        self.root.wait_window(d)
        if d.result:
            self._name_and_make([str(d.result)], "My voice")

    def _name_and_make(self, files, guess):
        name = simpledialog.askstring("Name this voice", "What should this voice be called?\n"
                                      "(Short and simple, e.g. Mike — you'll use it in [brackets] for scripts)",
                                      initialvalue=guess, parent=self.root)
        if not name or not Engine.clean_name(name):
            return
        if Engine.clean_name(name) in Engine.list_voices():
            if not messagebox.askyesno("Replace?", f"A voice called “{name}” already exists. Replace it?"):
                return
        self.set_busy(True, "Making the voice…")
        self.progress.config(mode="indeterminate")
        self.progress.start(12)
        self.run_bg(self._make_voice, name, list(files), self.clean_var.get())

    def _make_voice(self, name, files, clean):
        result = self.engine.create_voice(name, files, clean=clean,
                                          progress=lambda m: self.events.put(("status", m)))
        self.events.put(("voice_made", result))

    def on_status(self, msg):
        self.status.config(text=msg, fg=MUTED)

    def on_voice_made(self, result):
        name, secs, notes = result
        self.progress.stop()
        self.progress.config(mode="determinate", value=0)
        self.set_busy(False)
        self.refresh_voices(select=name)
        tip = "  Tip: a bit more audio (10–20 s) usually sounds better." if secs < 6 else ""
        extra = f" — {', '.join(notes)}" if notes else ""
        self.status.config(text=f"✅ Voice “{name}” saved ({secs:.0f} s of audio{extra}).{tip}  "
                                "Click ▶ Hear it to check.", fg=GREEN)

    def hear_voice(self):
        v = self.voice_var.get()
        p = Engine.reference_path(v) if v else None
        if p and p.exists():
            play_wav(p)
        else:
            messagebox.showinfo("Mynah", "Make a voice first with “New voice”.")

    def delete_voice(self):
        v = self.voice_var.get()
        if v and v in Engine.list_voices() and messagebox.askyesno("Delete voice", f"Delete the voice “{v}”?"):
            self.engine.delete_voice(v)
            self.refresh_voices()

    def add_speaker(self):
        v = self.voice_var.get()
        if v not in Engine.list_voices():
            messagebox.showinfo("Mynah", "Pick a voice in step 1 first — its name gets added as [Name].")
            return
        idx = self.text.index("insert")
        prefix = "" if idx.endswith(".0") else "\n"
        self.text.insert("insert", f"{prefix}[{v}] ")
        self.text.focus_set()

    # ------------------------------------------------------------ speaking
    def speak(self):
        voice = self.voice_var.get()
        text = self.text.get("1.0", "end").strip()
        if voice not in Engine.list_voices():
            messagebox.showinfo("Mynah", "Step 1 first: click “New voice” and pick some audio or video files.")
            return
        if not text:
            messagebox.showinfo("Mynah", "Step 2 first: type something for the voice to say.")
            return
        stop_audio()
        self.stop_flag = False
        self.progress.config(value=0)
        self.set_busy(True, "Getting the voice ready…", stoppable=True)
        self.run_bg(self._speak, voice, text, self.style_var.get(), self.fx(), self.fmt_var.get())

    def request_stop(self):
        self.stop_flag = True
        self.status.config(text="Stopping after this sentence…")

    def fx(self):
        return {"enhance": self.enh_var.get(), "speed": float(self.speed_var.get()),
                "pitch": float(self.pitch_var.get()), "preset": self.preset_var.get(),
                "loudness": self.loud_var.get()}

    def reset_fx(self):
        self.preset_var.set("Natural")
        self.speed_var.set(1.0)
        self.pitch_var.set(0.0)
        self.enh_var.set(False)
        self.loud_var.set(True)

    def _speak(self, voice, text, style, fx, fmt):
        take = self.engine.make_take(
            voice, text, style,
            on_progress=lambda i, n, v: self.events.put(("progress", (i, n, v))),
            should_stop=lambda: self.stop_flag)
        if take is None:
            self.events.put(("spoken", None))
            return
        self.events.put(("status", "Finishing the sound…"))
        play, saved, notes = self.engine.render(take, fx, fmt)
        self.events.put(("spoken", (take, play, saved, notes)))

    def on_progress(self, data):
        i, n, v = data
        self.progress.config(value=100 * i / max(n, 1))
        if i < n:
            self.status.config(text=f"Speaking… part {i + 1} of {n}  ({v})", fg=MUTED)

    def on_spoken(self, result):
        self.set_busy(False)
        if result is None:
            self.progress.config(value=0)
            self.status.config(text="Stopped.", fg=MUTED)
            return
        take, play_path, saved, notes = result
        self.take = take
        self.fill_lines()
        self.show_result(play_path, saved, notes)

    def show_result(self, play_path, saved, notes, msg="✅ Done!"):
        self.last_output = play_path
        self.last_name = saved.stem
        extra = f"  ({', '.join(notes)})" if notes else ""
        self.status.config(text=f"{msg} Saved as {saved.name}{extra}", fg=GREEN)
        play_wav(play_path)

    # ------------------------------------------------------------ sound & lines
    def need_take(self):
        if self.take is None:
            messagebox.showinfo("Mynah", "Press SPEAK first.")
            return False
        if self.busy:
            return False
        return True

    def apply_fx(self):
        if not self.need_take():
            return
        stop_audio()
        self.set_busy(True, "Applying sound…")
        self.run_bg(self._apply_fx, self.fx(), self.fmt_var.get())

    def _apply_fx(self, fx, fmt):
        play, saved, notes = self.engine.render(self.take, fx, fmt)
        self.events.put(("rendered", (play, saved, notes)))

    def on_rendered(self, data):
        self.set_busy(False)
        self.show_result(*data, msg="✅ Sound updated!")

    def fill_lines(self, select=None):
        self.lines_box.delete(0, "end")
        multi = len({l["voice"] for l in self.take["lines"]}) > 1
        for i, line in enumerate(self.take["lines"]):
            who = f"[{line['voice']}] " if multi else ""
            self.lines_box.insert("end", f" {i + 1}. {who}{line['text']}")
        if select is not None:
            self.lines_box.selection_set(select)
            self.lines_box.see(select)

    def selected_line(self):
        if not self.need_take():
            return None
        sel = self.lines_box.curselection()
        if not sel:
            if len(self.take["lines"]) == 1:
                return 0
            messagebox.showinfo("Mynah", "Click a line in the list first.")
            return None
        return sel[0]

    def play_line(self):
        i = self.selected_line()
        if i is None:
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

    def redo_line(self, new_text=None):
        i = self.selected_line()
        if i is None:
            return
        stop_audio()
        self.set_busy(True, f"Redoing line {i + 1}…")
        self.progress.config(mode="indeterminate")
        self.progress.start(12)
        self.run_bg(self._redo_line, i, new_text, self.fx(), self.fmt_var.get())

    def edit_line(self):
        i = self.selected_line()
        if i is None:
            return
        new = simpledialog.askstring("Change words", "Type the new wording for this line.\n"
                                     "Tip: spell tricky words how they sound (e.g. “Kef-ear-man”).",
                                     initialvalue=self.take["lines"][i]["text"], parent=self.root)
        if new and new.strip():
            self.redo_line_with(i, new)

    def redo_line_with(self, i, text):
        self.lines_box.selection_clear(0, "end")
        self.lines_box.selection_set(i)
        self.redo_line(new_text=text)

    def _redo_line(self, i, new_text, fx, fmt):
        self.engine.redo_line(self.take, i, new_text)
        line_play, _, _ = self.engine.render(self.take, fx, only=i)
        play, saved, notes = self.engine.render(self.take, fx, fmt)
        self.events.put(("line_redone", (i, line_play, play, saved, notes)))

    def on_line_redone(self, data):
        i, line_play, play, saved, notes = data
        self.progress.stop()
        self.progress.config(mode="determinate", value=100)
        self.set_busy(False)
        self.fill_lines(select=i)
        self.last_output, self.last_name = play, saved.stem
        self.status.config(text=f"✅ Line {i + 1} redone — playing it now. The full file is updated too "
                                f"(▶ Play again to hear everything).", fg=GREEN)
        play_wav(line_play)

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
                self.status.config(text=f"💾 Saved to {dest}", fg=GREEN)
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Mynah", f"Couldn't save that file.\n\n{e}")

    def on_close(self):
        stop_audio()
        self.root.destroy()
        os._exit(0)  # don't wait for a generation thread


def main():
    if sys.stdout is None or sys.stderr is None:  # started without a console (pythonw)
        log = open(Path(__file__).with_name("log.txt"), "w", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stderr = log
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
        except Exception:  # noqa: BLE001
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
