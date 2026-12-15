"""Package only tracked public sources or pinned fonts for a guest."""

import tarfile


def public_file(entry):
    if (
        not entry.isfile()
        or entry.name.startswith("/")
        or ".." in entry.name.split("/")
    ):
        raise ValueError(f"Unexpected deployment path {entry.name!r}")
    entry.mode = 0o755 if entry.mode & 0o111 else 0o644
    entry.uid = entry.gid = 0
    entry.uname = entry.gname = "root"
    return entry


def write_payload(stream, files):
    # The controller and host use umask 077 for private state. None of that
    # state is part of this payload. Guest services run as unprivileged users.
    with tarfile.open(fileobj=stream, mode="w:gz") as bundle:
        for name, path in files.items():
            if not name or name.startswith("/") or ".." in name.split("/"):
                raise ValueError(f"Unexpected deployment path {name!r}")
            bundle.add(path, name, recursive=False, filter=public_file)
