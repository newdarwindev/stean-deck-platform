"""Stage signed-index Debian main packages and commit-pinned MIT game releases."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "modules/telemetry/fixtures/arcade-lock.json"
DEST = "/opt/stean/arcade-cache"


def sources(lock):
    result = {}
    for package in lock["packages"].values():
        path = package["file"]
        if (
            not path.startswith("pool/main/")
            or ".." in path
            or not path.endswith(".deb")
        ):
            raise ValueError("Requires Debian main")
        result[package["sha256"]] = "https://deb.debian.org/debian/" + path
    for rom in lock["roms"].values():
        if not re.fullmatch(r"[a-f0-9]{40}", rom["commit"]):
            raise ValueError("A ROM must be pinned to a source revision")
        prefix = (
            f"https://raw.githubusercontent.com/{rom['repository']}/{rom['commit']}/"
        )
        result[rom["sha256"]] = prefix + rom["path"]
        result[rom["licenseSHA256"]] = prefix + "LICENSE"
    if any(not re.fullmatch(r"[a-f0-9]{64}", key) for key in result):
        raise ValueError("Missing content digest")
    return result


def cache_file(folder, key, url):
    path = folder / key
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            partial = Path(temp) / "download"
            subprocess.run(
                [
                    "curl",
                    "-fLsS",
                    "--proto",
                    "=https",
                    "--max-time",
                    "180",
                    "--retry",
                    "3",
                    "-o",
                    str(partial),
                    url,
                ],
                check=True,
            )
            if hashlib.sha256(partial.read_bytes()).hexdigest() != key:
                raise ValueError("Invalid archive from " + url)
            partial.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != key:
        raise ValueError("Incorrect cached asset " + key)
    return path


def stage(cache, remote, push):
    directory = cache / "arcade"
    directory.mkdir(mode=0o700, exist_ok=True)
    urls = sources(json.loads(LOCK.read_text()))
    with ThreadPoolExecutor(3) as pool:
        files = dict(
            zip(urls, pool.map(lambda k: cache_file(directory, k, urls[k]), urls))
        )
    sums = "".join(f"{key}  {key}\n" for key in files).encode()
    for role in ("left", "right"):
        installed = remote(
            role, f"if test -d {DEST}; then ls -1 {DEST}; fi"
        ).splitlines()
        missing = {k: v for k, v in files.items() if k not in installed}
        if missing:
            push(role, missing, DEST)
        remote(role, f"cd {DEST} && sha256sum -c --strict --quiet", sums)
        print(
            f"{role}: verified {len(files)} offline media objects ({len(missing)} new)",
            flush=True,
        )
