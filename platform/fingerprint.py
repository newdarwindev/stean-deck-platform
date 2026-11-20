"""Fingerprint the complete set of files used to deploy and verify the platform."""

import hashlib
from pathlib import Path


def fingerprint(root):
    digest = hashlib.sha256()
    files = [root / "Makefile"]
    for name in ("modules", "platform", "profiles", "tests"):
        files.extend(
            p
            for p in (root / name).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        )
    for path in sorted(files):
        digest.update(
            path.relative_to(root).as_posix().encode()
            + b"\0"
            + hashlib.sha256(path.read_bytes()).digest()
        )
    return digest.hexdigest()


if __name__ == "__main__":
    print(fingerprint(Path(__file__).resolve().parents[1]))
