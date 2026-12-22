"""Starts Mynah and makes sure any crash is shown on screen and written to log.txt.

Uses only the standard library, so it works even when a package is broken.
"""

import datetime
import faulthandler
import os
import platform
import sys
import traceback
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
LOG = APP_DIR / ("log-server.txt" if "--server" in sys.argv else "log-live.txt" if "--live" in sys.argv else "log.txt")


def open_log():
    f = open(LOG, "w", encoding="utf-8", buffering=1)  # noqa: SIM115
    try:
        version = (APP_DIR / "VERSION").read_text().strip()
    except OSError:
        version = "?"
    f.write(f"Mynah {version} started {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
    f.write(f"Python {sys.version.split()[0]} ({sys.executable}) on {platform.platform()}\n\n")
    return f


def show_error(text):
    title = "Mynah couldn't start"
    msg = (f"{text}\n\nThe full details are in:\n{LOG}\n\n"
           "Tip: double-click setup.bat to repair the install, then try again.")
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, msg)
        root.destroy()
        return
    except Exception:  # noqa: BLE001
        pass
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, title, 0x10)
            return
        except Exception:  # noqa: BLE001
            pass
    print(title + "\n" + msg, file=sys.__stderr__ or sys.stderr)


def main():
    os.chdir(APP_DIR)
    sys.path.insert(0, str(APP_DIR))
    log = open_log()
    if sys.stdout is None or sys.stderr is None or "--console" not in sys.argv:
        sys.stdout = sys.stderr = log
    faulthandler.enable(log)  # also records hard crashes (e.g. a broken GPU driver)

    if "--server" in sys.argv:
        # No window: just the voice server for other apps (started by the Local AI Coding Manager).
        idle = 0
        if "--idle-exit" in sys.argv:
            try:
                idle = int(sys.argv[sys.argv.index("--idle-exit") + 1])
            except (IndexError, ValueError):
                idle = 0
        try:
            import voiceserver
            voiceserver.run_background(idle, "cpu" if "--cpu" in sys.argv else None)
        except BaseException:  # noqa: BLE001
            log.write("\n" + traceback.format_exc())
            log.flush()
            sys.exit(1)
        return

    try:
        if "--live" in sys.argv:
            # The Mynah Live app: just the live voice page.
            import voiceserver
            voiceserver.run_live(attach="--attach" in sys.argv)
            return
        window = None
        if "--classic" not in sys.argv:
            try:
                import mynah
                window = mynah.build()
            except Exception:  # noqa: BLE001
                log.write("\nModern window failed - falling back to the classic window:\n")
                log.write(traceback.format_exc() + "\n")
                log.flush()
                window = None
        if window is not None:
            window.mainloop()
        else:
            import mynah_classic
            mynah_classic.main()
    except SystemExit:
        raise
    except BaseException as e:  # noqa: BLE001
        tb = traceback.format_exc()
        log.write("\n" + tb)
        log.flush()
        short = f"{type(e).__name__}: {e}"
        if isinstance(e, ModuleNotFoundError):
            short += "\n\nA required part isn't installed."
        show_error(short[:600])
        sys.exit(1)


if __name__ == "__main__":
    main()
