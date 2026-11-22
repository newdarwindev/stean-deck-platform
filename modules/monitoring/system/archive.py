"""Archive CRI logs with inode anchors and bounded, persistent generations."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import time

from storage import publish, read

PER_GENERATION = 2 * 1024**2
TOTAL_LIMIT = 96 * 1024**2
GENERATIONS = 5
TAIL_WINDOW = 256
RAW_LOG = re.compile(r"^\d+\.log$")


def identity(path):
    data = path.lstat()
    return (data.st_dev, data.st_ino) if stat.S_ISREG(data.st_mode) else None


def consume(anchor, archive, state):
    """Copy the latest bounded range, splitting at truncation and size limits."""
    previous = state["cursor"]
    with anchor.open("rb") as source:
        observed = os.fstat(source.fileno()).st_size
        source.seek(max(previous - TAIL_WINDOW, 0))
        prior = source.read(min(previous, TAIL_WINDOW))
        if previous > observed or sha256(prior).hexdigest() != state.get(
            "tail", sha256(b"").hexdigest()
        ):
            state.update(generation=state["generation"] + 1, cursor=0, stored=0)
        # A large backlog can only retain the configured number of recent segments.
        limit = PER_GENERATION * GENERATIONS
        if observed - state["cursor"] > limit:
            state.update(
                generation=state["generation"] + 1, cursor=observed - limit, stored=0
            )
        cursor = state["cursor"]
        source.seek(cursor)
        while observed > cursor:
            if state["stored"] == PER_GENERATION:
                state.update(generation=state["generation"] + 1, stored=0)
            target = archive / f"{state['generation']:08d}.log"
            with target.open("a+b") as output:
                actual = output.seek(0, os.SEEK_END)
                if actual < state["stored"]:
                    state["stored"] = actual
                output.truncate(state["stored"])
                output.seek(0, os.SEEK_END)
                content = source.read(
                    min(observed - cursor, PER_GENERATION - state["stored"])
                )
                if not content:
                    break
                output.write(content)
                state["stored"] += len(content)
                cursor += len(content)
                output.flush()
                os.fsync(output.fileno())
        source.seek(max(cursor - TAIL_WINDOW, 0))
        state.update(
            cursor=cursor,
            tail=sha256(source.read(min(cursor, TAIL_WINDOW))).hexdigest(),
        )


def cycle(source, destination, filename=None):
    source = source.resolve()
    streams = {}
    paths = [source / filename] if filename else source.glob("*/*/*.log")
    for path in paths:
        try:
            if (
                (filename or RAW_LOG.fullmatch(path.name))
                and path.resolve() == path
                and identity(path)
            ):
                key = sha256(str(path.relative_to(source)).encode()).hexdigest()
                streams[key] = path
        except FileNotFoundError:
            continue

    for key in sorted(
        set(streams) | {entry.name for entry in destination.iterdir() if entry.is_dir()}
    ):
        archive = destination / key
        archive.mkdir(mode=0o700, exist_ok=True)
        state_path = archive / "state.json"
        anchor = archive / "anchor"
        state = read(state_path, {"generation": 0, "cursor": 0, "stored": 0})
        path = streams.get(key)
        try:
            old = identity(anchor)
        except FileNotFoundError:
            old = None
        if old:
            consume(anchor, archive, state)
        new = None
        try:
            new = identity(path) if path else None
            if new and new != old:
                link = archive / ".pending"
                link.unlink(missing_ok=True)
                os.link(path, link, follow_symlinks=False)
                if identity(link) != new:
                    link.unlink()
                    continue
                marker = list(new)
                if state.get("inode") != marker:
                    state = {
                        "generation": state["generation"] + 1,
                        "cursor": 0,
                        "stored": 0,
                        "inode": marker,
                        "source": str(path.relative_to(source)),
                    }
                link.replace(anchor)
                consume(anchor, archive, state)
            elif not new and old:
                # Wait for kubelet to release its FD after a stream disappears.
                state.setdefault("missingSince", time.time())
                if time.time() - state["missingSince"] >= 60:
                    anchor.unlink()
            elif (
                not new
                and time.time() - state.get("missingSince", time.time()) >= 86400
            ):
                for item in archive.iterdir():
                    item.unlink()
                archive.rmdir()
                continue
            elif new:
                state.pop("missingSince", None)
        except FileNotFoundError:
            # Rotation or removal between enumeration and linking is retried.
            pass
        if new or state["generation"] or anchor.exists():
            publish(state_path, state, 0o600)
        for stale in sorted(archive.glob("*.log"))[:-GENERATIONS]:
            stale.unlink()
    files = sorted(destination.glob("*/*.log"), key=lambda path: path.stat().st_mtime)
    total = sum(path.stat().st_size for path in files)
    for path in files:
        if total <= TOTAL_LIMIT:
            break
        total -= path.stat().st_size
        path.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("/var/log/pods"))
    parser.add_argument(
        "--destination", type=Path, default=Path("/var/log/stean-archive")
    )
    parser.add_argument("--filename")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    while True:
        cycle(args.source, args.destination, args.filename)
        if args.once:
            return
        time.sleep(5)


if __name__ == "__main__":
    main()
