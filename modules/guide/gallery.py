"""Only the individually reviewed release objects may enter a public guide."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

from guide_catalog import BASE, commands
import previews

URL = "https://github.com/newdarwindev/stean-deck-platform/releases/download/"
CACHE = Path.home() / ".cache/stean-deck/guide-art"
MAX_TOTAL = 2 * 1024**2


def approved(data, manifest):
    release = manifest["release"]
    if not re.fullmatch(r"fixture-previews-[0-9]{8}\.[0-9]+", release):
        raise ValueError("Unexpected gallery release")
    paths = {item["path"] for item in commands(data)}
    for key, digest in manifest["files"].items():
        if (
            not previews.supported(key)
            or key not in paths
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError("Unexpected gallery entry")
        yield key, digest, URL + release + "/" + key.replace("/", "-") + ".jpg"


def obtain(row, folder):
    key, digest, url = row
    item = folder / (digest + ".jpg")

    def checked(path):
        if (
            not path.is_symlink()
            and path.is_file()
            and path.stat().st_size <= previews.MAX_SIZE
        ):
            blob = path.read_bytes()
            if sha256(blob).hexdigest() == digest:
                return previews.image_bytes(blob)

    if result := checked(item):
        return key, result
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        dest = Path(tmp) / "preview"
        subprocess.run(
            [
                "curl",
                "-q",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "-fsSL",
                "--retry",
                "2",
                "--max-time",
                "40",
                "--max-filesize",
                str(previews.MAX_SIZE),
                url,
                "-o",
                dest,
            ],
            check=True,
            timeout=135,
        )
        if not (content := checked(dest)):
            raise ValueError(f"Unverified gallery image for {key}")
        dest.replace(item)
        return key, content


def load(data, folder=CACHE):
    manifest = json.loads((BASE / "gallery.json").read_bytes())
    rows = list(approved(data, manifest))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        result = dict(pool.map(lambda row: obtain(row, folder), rows))
    if sum(map(len, result.values())) > MAX_TOTAL:
        raise ValueError(
            "Curate a smaller gallery to keep both publications lightweight"
        )
    return result
