"""Deterministic archives for guest sources, pinned packages and fonts."""

import gzip
from pathlib import PurePosixPath
import tarfile


def safe_name(name):
    path = PurePosixPath(name)
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or str(path) != name
        or any(ord(c) < 32 for c in name)
    ):
        raise ValueError(f"Unexpected deployment path {name!r}")
    return name


def public_file(entry):
    safe_name(entry.name)
    if not entry.isfile():
        raise ValueError(f"Unexpected deployment path {entry.name!r}")
    entry.mode = 0o755 if entry.mode & 0o111 else 0o644
    entry.uid = entry.gid = entry.mtime = 0
    entry.uname = entry.gname = "root"
    entry.pax_headers.clear()
    return entry


def write_payload(stream, files):
    # Do not encode the account, machine clock, cache path or controller umask.
    with gzip.GzipFile(
        filename="", fileobj=stream, mode="wb", compresslevel=3, mtime=0
    ) as out:
        with tarfile.open(fileobj=out, mode="w|") as bundle:
            for name, path in files.items():
                safe_name(name)
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f"Expected a regular file for {name!r}")
                bundle.add(path, name, recursive=False, filter=public_file)
