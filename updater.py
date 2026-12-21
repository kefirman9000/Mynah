"""Mynah updater: checks GitHub for a newer version and installs it in place.

No git needed. Your voices, outputs and installed packages are never touched.
Run directly (update.bat) or used by the app's "Update" button.
"""

import io
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = "kefirman9000/mynah"
BRANCH = "main"
APP_DIR = Path(__file__).resolve().parent
VERSION_FILE = APP_DIR / "VERSION"
KEEP = {"voices", "outputs", "temp", ".venv", ".venv-qwen", ".venv-seedvc", "seed-vc", "seedvc-log.txt", "seedvc-live-log.txt", "log.txt", "log-server.txt", "log-live.txt",
        "qwen-log.txt", ".git", "pronunciations.json", "settings.json"}
TIMEOUT = 15


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mynah-updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310
        return r.read()


def parse_version(v):
    parts = []
    for p in str(v).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts + [0] * (3 - len(parts)))


def local_version():
    try:
        return VERSION_FILE.read_text().strip()
    except OSError:
        return "0.0.0"


def latest_version():
    """Return (version, notes) of the newest version on GitHub."""
    raw = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
    version = _get(f"{raw}/VERSION").decode().strip()
    notes = ""
    try:
        changelog = _get(f"{raw}/CHANGELOG.md").decode()
        # first section = newest release
        sections = changelog.split("\n## ")
        if len(sections) > 1:
            notes = "## " + sections[1].strip()
    except Exception:  # noqa: BLE001
        pass
    return version, notes


def check():
    """Return dict(current, latest, available, notes). Raises on network errors."""
    cur = local_version()
    new, notes = latest_version()
    return {"current": cur, "latest": new, "available": parse_version(new) > parse_version(cur), "notes": notes}


def apply_update(progress=print):
    """Download the newest code and copy it over this folder. Returns the new version."""
    progress("Downloading update…")
    data = _get(f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.zip")
    progress("Installing update…")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        root = names[0].split("/")[0] + "/"
        for name in names:
            rel = name[len(root):]
            if not rel or rel.split("/")[0] in KEEP:
                continue
            target = APP_DIR / rel
            if name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            content = z.read(name)
            if target.exists() and target.read_bytes() == content:
                continue  # unchanged (also avoids rewriting update.bat while it runs)
            tmp = target.with_name(target.name + ".new")
            tmp.write_bytes(content)
            tmp.replace(target)
    new = local_version()
    progress(f"Updated to version {new}.")
    return new


def main():
    print(f"Mynah updater  ({REPO})")
    try:
        info = check()
    except Exception as e:  # noqa: BLE001
        print(f"Couldn't reach GitHub: {e}")
        return 1
    print(f"You have: {info['current']}   Newest: {info['latest']}")
    if not info["available"] and "--force" not in sys.argv:
        print("You're up to date!")
        return 0
    if info["notes"]:
        print("\n" + info["notes"] + "\n")
    try:
        apply_update()
    except Exception as e:  # noqa: BLE001
        print(f"Update failed: {e}")
        return 1
    print("Done! Start Mynah again to use the new version.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
