"""Measure guest storage and persist independently rearmed space alerts."""

import argparse
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

STATE = Path("/var/lib/stean-health")
CLAIMS = Path("/var/lib/rancher/k3s/storage")
GIB = 1024**3


def read(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def publish(path, value, mode=0o640):
    """Replace a published snapshot with a complete, durable JSON document."""
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        try:
            os.fchmod(stream.fileno(), mode)
            os.fchown(stream.fileno(), -1, path.parent.stat().st_gid)
            json.dump(value, stream, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(stream.name, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def json_command(*command, timeout=8):
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    # smartctl's nonzero status can accompany useful health JSON.
    return json.loads(result.stdout)


def volume_free(path):
    """Return free space in the mounted filesystem and its specific backing thin pool."""
    stat = os.statvfs(path)
    result = {
        "filesystemFreeBytes": stat.f_bavail * stat.f_frsize,
        "filesystemTotalBytes": stat.f_blocks * stat.f_frsize,
        "thinPoolFreeBytes": None,
        "backingFilesystemFreeBytes": None,
    }
    try:
        mount = subprocess.check_output(
            ("findmnt", "-n", "-o", "MAJ:MIN", "--target", path), text=True, timeout=4
        ).strip()
        rows = json_command(
            "lvs",
            "--reportformat",
            "json",
            "--units",
            "b",
            "--nosuffix",
            "-o",
            "vg_name,lv_name,lv_kernel_major,lv_kernel_minor,pool_lv,lv_size,data_percent",
        )["report"][0]["lv"]
        lv = next(
            row
            for row in rows
            if mount == row["lv_kernel_major"] + ":" + row["lv_kernel_minor"]
        )
        pool = next(
            row
            for row in rows
            if row["vg_name"] == lv["vg_name"] and row["lv_name"] == lv["pool_lv"]
        )
        percent = Decimal(pool["data_percent"])
        if 0 <= percent <= 100:
            result["thinPoolFreeBytes"] = int(
                Decimal(pool["lv_size"]) * (100 - percent) / 100
            )
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        IndexError,
        StopIteration,
        InvalidOperation,
    ):
        pass
    available = [result["filesystemFreeBytes"]]
    if result["thinPoolFreeBytes"] is not None:
        available.append(result["thinPoolFreeBytes"])
    backing = Path("/var/lib/stean-claim-volume/pv.img")
    if path == CLAIMS and result["thinPoolFreeBytes"] is not None and backing.is_file():
        host = os.statvfs(backing)
        result["backingFilesystemFreeBytes"] = host.f_bavail * host.f_frsize
        available.append(result["backingFilesystemFreeBytes"])
    result["availableBytes"] = min(available)
    return result


def update_latches(state, free, now, warning, urgent, rearm=300):
    transitions = []
    previous = state.get("sampledAt", now)
    gap = not 0 <= now - previous <= 10
    for level, threshold in (("warning", warning), ("urgent", urgent)):
        latch = state.setdefault(level, {"active": False, "aboveSince": None})
        if free is None or free <= threshold:
            latch["aboveSince"] = None
            if free is not None and not latch["active"]:
                latch["active"] = True
                transitions.append(level)
        elif latch["active"]:
            if gap or latch["aboveSince"] is None:
                latch["aboveSince"] = now
            if now - latch["aboveSince"] >= rearm:
                latch.update(active=False, aboveSince=None)
                transitions.append(level + " rearmed")
    state["sampledAt"] = now
    return transitions


def sample(path, output, warning, urgent, now):
    state = read(output, {})
    try:
        volume = volume_free(path)
    except OSError:
        volume = None
    events = update_latches(
        state, volume["availableBytes"] if volume else None, now, warning, urgent
    )
    state["volume"] = volume
    publish(output, state)
    for event in events:
        print(f"Workspace storage {event}", flush=True)
    return state


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", type=Path, default=CLAIMS)
    parser.add_argument("--output", type=Path, default=STATE / "storage.json")
    parser.add_argument("--warning", type=int, default=90 * GIB)
    parser.add_argument("--urgent", type=int, default=85 * GIB)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if args.urgent >= args.warning:
        parser.error("Urgent threshold must be below warning")
    while True:
        sample(args.path, args.output, args.warning, args.urgent, time.time())
        if args.once:
            return
        time.sleep(5)


if __name__ == "__main__":
    main()
