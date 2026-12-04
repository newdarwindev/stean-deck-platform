"""Cache upstream media by digest and commit each verified file atomically."""

import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import installation

ROOT = Path(__file__).resolve().parents[2]
CACHE = (
    Path(os.environ.get("SDP_STATE", Path.home() / ".local/state/stean-deck-platform"))
    / "cache"
)


def fetch(item):
    name, spec = item
    target = CACHE / spec["sha256"]

    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    if target.is_file() and digest(target) == spec["sha256"]:
        return
    with tempfile.NamedTemporaryFile(dir=CACHE) as temp:
        subprocess.run(
            [
                "curl",
                "--fail",
                "--location",
                "--silent",
                "--show-error",
                "--retry",
                "4",
                "--output",
                temp.name,
                spec["url"],
            ],
            check=True,
        )
        if digest(Path(temp.name)) != spec["sha256"]:
            raise ValueError(f"Media digest mismatch for {name}")
        os.link(temp.name, target)
    print(f"Verified {name}", flush=True)


if __name__ == "__main__":
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(
                fetch, json.loads((ROOT / "platform/media.json").read_text()).items()
            )
        )
