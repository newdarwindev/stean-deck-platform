"""Archive closed segments on their own filesystem without discarding history."""

import hashlib
import os
from pathlib import Path
import stat
import tempfile

EVENT_LIMIT = 1024 * 1024
SERIAL_LIMIT = 8 * EVENT_LIMIT


def digest(stream):
    stream.seek(0)
    sha = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        sha.update(block)
    return sha.hexdigest()


def prepare(path, limit=None):
    """Restrict an existing file. Only pass a limit between writers.

    Archive by rename after two complete reads of a stable regular file. The
    original inode, bytes and mtime stay intact. No archive is ever pruned.
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.getuid()
        ):
            raise ValueError("Not an owned standalone log")
        if stat.S_IMODE(info.st_mode) != 0o600:
            os.fchmod(fd, 0o600)
        if limit is None or info.st_size < limit:
            return None
        checksum = digest(stream)
        if (
            digest(stream) != checksum
            or os.fstat(fd).st_size != info.st_size
            or path.lstat().st_mtime_ns != info.st_mtime_ns
            or not os.path.samestat(info, path.lstat())
        ):
            raise RuntimeError("Log changed during verification")
        # No shared archive filenames, even if two sessions log identical data.
        folder = Path(tempfile.mkdtemp(dir=path.parent, prefix="archive-"))
        target = folder / f"{path.name}.{checksum}"
        path.rename(target)
        if not os.path.samestat(info, target.lstat()):
            raise RuntimeError("Archived log identity changed")
        return target


def restrict_retained(state, roles):
    for name in (
        "workspace-events.jsonl",
        "boot-verification.log",
        "claim-allocations.jsonl",
    ):
        prepare(state / name)
    for role in roles:
        prepare(state / role / "serial.log")
