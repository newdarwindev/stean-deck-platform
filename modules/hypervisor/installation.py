"""Load installation paths and reject an unavailable data filesystem."""
import json
import os
from pathlib import Path
import subprocess

CONFIG = Path(os.environ.get("SDP_CONFIG", Path.home() / ".config/stean-deck-platform/installation.json"))
settings = json.loads(CONFIG.read_text()) if CONFIG.is_file() else {}
for key, value in settings.get("environment", {}).items():
    os.environ.setdefault(key, value)


def check_storage():
    mount = settings.get("mount")
    if mount:
        actual = subprocess.check_output(["findmnt", "-rn", "-M", mount, "-o", "UUID"], text=True).strip()
        if actual != settings["uuid"]:
            raise RuntimeError("Stean Deck data filesystem UUID mismatch")

check_storage()

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--get":
        print(os.environ.get(sys.argv[2], ""))
