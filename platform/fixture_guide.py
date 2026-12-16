"""Build on the controller and verify the same public documents in each guest."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from fingerprint import fingerprint

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    "index.html": ("html", b"<!doctype html>"),
    "fixtures.json": ("html", b'{"version":1,"bindings":{'),
    "stean-controller.pdf": ("pdf", b"%PDF-"),
    "stean-fixtures.pdf": ("pdf", b"%PDF-"),
}
LIMIT = 8 * 1024 * 1024
VIEWER = {"guide/fixtures.json", "guide/stean-controller.pdf"}


def manifest(source, parts):
    details = {}
    if parts.keys() != FILES.keys():
        raise ValueError("Incomplete fixture guide")
    for name, content in parts.items():
        if not 0 < len(content) <= LIMIT or not content.startswith(FILES[name][1]):
            raise ValueError("Invalid published document " + name)
        details[name] = dict(
            size=len(content), sha256=hashlib.sha256(content).hexdigest()
        )
    index = json.loads(parts["fixtures.json"])
    if index.get("pdfSHA256") != details["stean-controller.pdf"]["sha256"]:
        raise ValueError("The page index and controller PDF were created separately")
    return dict(source=source, files=details)


def payload(source, target="strix"):
    if target not in ("strix", "bazzite"):
        raise ValueError("Unknown fixture guide edition")
    # Always render into a fresh directory. Never transmit other local artifacts.
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(
            ["bash", "modules/guide/build.sh", "--output", t, "--target", target],
            cwd=ROOT,
            check=True,
        )
        parts = {
            name: (
                Path(t) / ("bazzite" if target == "bazzite" else "") / folder / name
            ).read_bytes()
            for name, (folder, _) in FILES.items()
        }
    if json.loads(parts["fixtures.json"])["controller"]["target"] != target:
        raise ValueError("Wrong controller edition")
    return encode(source, parts)


def encode(source, parts):
    header = json.dumps(manifest(source, parts), sort_keys=True).encode()
    return header + b"\n" + b"".join(parts[name] for name in FILES)


def receive(stream, folder, source):
    header = json.loads(stream.readline(1024))
    parts = {}
    for name in FILES:
        size = header["files"][name]["size"]
        if type(size) is not int or not 0 < size <= LIMIT:
            raise ValueError("Invalid guide size")
        parts[name] = stream.read(size)
    if stream.read(1) or manifest(source, parts) != header:
        raise ValueError("Fixture guide does not match the controller")
    folder.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        for name, content in {
            **parts,
            "manifest.json": json.dumps(header, sort_keys=True).encode(),
        }.items():
            path = Path(tmp) / name
            path.write_bytes(content)
            path.replace(folder / name)


def verified(folder, source):
    paths = {name: folder / name for name in FILES}
    header = json.loads((folder / "manifest.json").read_text())
    if any(p.is_symlink() or p.stat().st_size > LIMIT for p in paths.values()):
        raise ValueError("Unexpected guide cache entry")
    if manifest(source, {name: p.read_bytes() for name, p in paths.items()}) != header:
        raise ValueError(
            "Guide is stale or damaged. Run make target on the controller."
        )
    return {"guide/" + name: p for name, p in paths.items()}


def verify_guests(folder, source, guest):
    paths = verified(folder, source)
    checks = {
        name: hashlib.sha256(p.read_bytes()).hexdigest() for name, p in paths.items()
    }
    for role in ("left", "right", "viewer"):
        rows = "".join(
            f"{digest}  {name}\n"
            for name, digest in checks.items()
            if role != "viewer" or name in VIEWER
        )
        guest(role, "cd /opt/stean && sha256sum --check --quiet", rows.encode())
    return checks


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "modules/hypervisor"))
    from guest import STATE

    os.umask(0o077)
    if sys.argv[1:] != ["--receive"]:
        sys.exit("Use make target on the controller")
    receive(sys.stdin.buffer, STATE / "cache/fixture-guide", fingerprint(ROOT))
