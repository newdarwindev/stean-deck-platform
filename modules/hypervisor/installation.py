"""Load installation paths and reject an unavailable data filesystem."""

import json
import os
from pathlib import Path
import subprocess

CONFIG = Path(
    os.environ.get(
        "SDP_CONFIG", Path.home() / ".config/stean-deck-platform/installation.json"
    )
)
settings = json.loads(CONFIG.read_text()) if CONFIG.is_file() else {}
for key, value in settings.get("environment", {}).items():
    if key not in {"SDP_STATE", "TMPDIR", "CONTAINERS_STORAGE_CONF", "XDG_CACHE_HOME"}:
        raise ValueError(f"Unsupported installation path {key}")
    if not Path(value).is_absolute():
        raise ValueError(f"Expected absolute path for {key}")
    if key == "SDP_STATE" and os.environ.get(key, value) != value:
        raise RuntimeError("Refusing to change the registered state directory")
    os.environ[key] = value


def check_storage():
    mount = settings.get("mount")
    if mount:
        actual = subprocess.check_output(
            ["findmnt", "-rn", "-M", mount, "-o", "UUID"], text=True
        ).strip()
        if not actual or actual != settings["uuid"]:
            raise RuntimeError("Stean Deck data filesystem UUID mismatch")
        root = Path(mount).resolve()
        for key, value in settings["environment"].items():
            path = Path(os.environ[key]).resolve()
            if root not in path.parents or path != Path(value).resolve():
                raise RuntimeError(
                    f"Refusing an installation path outside the guarded volume: {key}"
                )


check_storage()

if __name__ == "__main__":
    import sys

    if len(sys.argv) == 3 and sys.argv[1] == "--get":
        print(os.environ.get(sys.argv[2], ""))
