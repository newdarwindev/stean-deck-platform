"""Stage a deterministic Bazzite controls bundle without changing the host."""

import argparse
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

NATIVE = Path(__file__).resolve().parent
MONITORING = NATIVE.parent
DECK = MONITORING.parent / "desktop/deck-screen"
UUID = "stean-controls@newdarwindev"
ARCHIVE = UUID + ".shell-extension.zip"
EXTENSION_FILES = ("extension.js", "metadata.json", "stylesheet.css", "shortcuts-grips.svg")
OUTPUTS = {
    "native/panel.py": MONITORING / "bazzite-control/panel.py",
    **{
        f"right-dashboard/{name}": MONITORING / "bazzite-host" / name
        for name in (
            "install.py", "controls.lua", "controls.py", "metrics.py",
            "performance.lua", "system.lua",
        )
    },
    **{
        f"controller/{name}": DECK / name
        for name in (
            "install.sh", "deck-screen-toggle.py", "deck-screen-toggle.service.in",
            "stean-deck-chat.service",
        )
    },
}
EXECUTABLES = {"controller/install.sh", "controller/deck-screen-toggle.py"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"not a regular package input: {path.name}")
    return path.read_bytes()


def bundle():
    extension = {name: read_file(NATIVE / name) for name in EXTENSION_FILES}
    metadata = json.loads(extension["metadata.json"])
    if metadata["uuid"] != UUID or metadata["shell-version"] != ["51"]:
        raise ValueError("unexpected GNOME module identity or version compatibility")
    payload = {name: read_file(path) for name, path in OUTPUTS.items()}
    if sha256(payload["native/panel.py"]).encode("ascii") not in extension["extension.js"]:
        raise ValueError("native helper does not match the renderer's trusted fingerprint")
    if sha256(payload["controller/deck-screen-toggle.py"]).encode("ascii") not in payload[
        "right-dashboard/metrics.py"
    ]:
        raise ValueError("right dashboard does not match the qualified toggle observer")
    archive = io.BytesIO()
    with ZipFile(archive, "w", compression=ZIP_STORED) as output:
        for name, content in sorted(extension.items()):
            item = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            output.writestr(item, content)
    payload[ARCHIVE] = archive.getvalue()
    manifest = {
        "schema": 1,
        "gnome_extension_version": metadata["version"],
        "gnome_members": {name: sha256(content) for name, content in sorted(extension.items())},
        "files": {name: sha256(content) for name, content in sorted(payload.items())},
    }
    payload["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    return payload


def build(destination):
    payload = bundle()
    # Use a new output directory; never overwrite an installed or staged bundle.
    destination.mkdir(mode=0o700)
    for name, data in sorted(payload.items()):
        path = destination / name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        with path.open("xb") as output:
            output.write(data)
        path.chmod(0o700 if name in EXECUTABLES else 0o600)
    return payload


def verify(destination):
    if destination.is_symlink() or not destination.is_dir():
        raise ValueError("expected an ordinary bundle directory")
    entries = list(destination.rglob("*"))
    payload = bundle()
    dirs = {str(Path(name).parent) for name in payload if Path(name).parent != Path(".")}
    if any(item.is_symlink() for item in entries):
        raise ValueError("bundle contains a symlink")
    if {str(item.relative_to(destination)) for item in entries if item.is_dir()} != dirs:
        raise ValueError("bundle directory inventory mismatch")
    if {str(item.relative_to(destination)) for item in entries if not item.is_dir()} != set(payload):
        raise ValueError("bundle file inventory mismatch")
    for name, expected in payload.items():
        if read_file(destination / name) != expected:
            raise ValueError(f"bundle byte mismatch: {name}")
    return payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("build", "verify"))
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    payload = (build if args.operation == "build" else verify)(args.destination)
    print(f"{ARCHIVE}  {sha256(payload[ARCHIVE])}")


if __name__ == "__main__":
    main()
