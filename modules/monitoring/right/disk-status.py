"""Print a compact inventory of local disks and their storage volumes."""

import json
import os
from pathlib import Path
import time
import subprocess
import sys

from conky_style import badge, literal, tint


MOUNT_LABELS = {
    "/srv/builds": "Builds",
    "/srv/kubernetes": "Kubernetes",
    "/srv/runspindle-capacity-20261115": "Fleet",
    "/srv/share64_relay": "Share64",
    "/var/lib/docker": "Docker",
}
DEVICE_LABELS = {"pve-transmission--data": "Transmission"}
COLUMN_WIDTH = 29
BAR_WIDTH = 7


def inventory(command, key):
    output = subprocess.check_output(command, text=True, timeout=4)
    return json.loads(output)[key]


def pool_status():
    try:
        sample = json.loads(
            Path("/var/lib/stean-host-capacity/sample.json").read_text()
        )
        if not 0 <= time.time() - sample["checked"] <= 90:
            return tint("Host capacity stale", "warning")
        root = sample["rootFreeBytes"] / 1024**3
        alert = sample["latch"]
        severity = (
            "urgent"
            if alert["urgent"]["active"]
            else "warning"
            if alert["warning"]["active"]
            else "normal"
        )
        return (
            tint(
                f"Host pool {sample['poolDataPercent']:.1f}% · meta {sample['poolMetadataPercent']:.1f}%",
                "muted",
            )
            + "\n"
            + tint(
                f"Host root {root:.1f}G free",
                "error" if root < 30 else "warning" if root <= 35 else "good",
            )
            + " · "
            + tint(
                "Data capacity " + severity,
                {"urgent": "error", "warning": "warning", "normal": "good"}[severity],
            )
        )
    except (OSError, ValueError, KeyError, TypeError):
        return tint("Host capacity unavailable", "warning")


def capacity_tone(percent):
    return "error" if percent >= 95 else "warning" if percent >= 90 else "good"


def size(amount):
    for unit in ("B", "K", "M", "G", "T", "P"):
        if amount < 1024 or unit == "P":
            precision = 1 if 0 < amount < 10 else 0
            return f"{amount:.{precision}f}".removesuffix(".0") + unit
        amount /= 1024


def cell(label, detail, width=COLUMN_WIDTH - 2):
    label = " ".join(label.split())
    limit = width - len(detail) - 1
    if len(label) > limit:
        label = label[: limit - 1] + "…"
    return f"{label} {detail}"


def usage_bar(percent):
    ticks = BAR_WIDTH * 2
    filled = (ticks * percent + 50) // 100
    if 0 < percent < 100:
        filled = max(1, min(ticks - 1, filled))
    blocks, half = divmod(filled, 2)
    return ("▄" * blocks + "▖" * half).ljust(BAR_WIDTH, "▁")


def mounted_cell(target):
    label = MOUNT_LABELS.get(target, target)
    try:
        stats = os.statvfs(target)
    except OSError:
        return tint(cell(label, "unavailable").ljust(COLUMN_WIDTH), "warning")
    used = stats.f_blocks - stats.f_bfree
    usable = used + stats.f_bavail
    percent = (100 * used + usable - 1) // usable if usable else 0
    available = stats.f_bavail * stats.f_frsize
    free = size(available)
    if target == "/":
        gib = available / 1024**3
        free = f"{gib:.1f}G"
    detail = f"{free} {percent}%"
    width = COLUMN_WIDTH - BAR_WIDTH - 3
    tone = capacity_tone(percent)
    reading = literal(cell(label, detail, width).ljust(width))
    bar = usage_bar(percent)
    filled = bar.rstrip("▁")
    return (
        reading
        + " "
        + tint(filled, tone)
        + tint(bar[len(filled) :], "track")
        + " " * (COLUMN_WIDTH - width - 1 - BAR_WIDTH)
    )


def storage_cells():
    devices = inventory(
        [
            "/usr/bin/lsblk",
            "--bytes",
            "--list",
            "--json",
            "--output",
            "NAME,MAJ:MIN,TYPE,SIZE,FSTYPE,LABEL",
        ],
        "blockdevices",
    )
    mounts = inventory(
        [
            "/usr/bin/findmnt",
            "--kernel",
            "--list",
            "--json",
            "--output",
            "MAJ:MIN,TARGET,SOURCE,FSROOT",
        ],
        "filesystems",
    )
    mounted = {}
    # Prefer the whole filesystem over bind aliases and put root first.
    for mount in sorted(
        mounts,
        key=lambda m: (
            m["target"] != "/",
            m["fsroot"] != "/",
            m["target"].count("/"),
            m["target"],
        ),
    ):
        if mount["source"].startswith("/dev/"):
            mounted.setdefault(mount["maj:min"], mount["target"])

    disks = [
        tint(
            cell(device["name"], f"{size(device['size'])} disk").ljust(COLUMN_WIDTH),
            "accent",
        )
        for device in devices
        if device["type"] == "disk"
    ]
    volumes = [mounted_cell(target) for target in mounted.values()]
    for device in devices:
        filesystem = device["fstype"]
        if (
            device["maj:min"] in mounted
            or device["type"] in ("disk", "loop")
            or not filesystem
            or filesystem in ("LVM2_member", "linux_raid_member")
        ):
            continue
        name = device["name"]
        label = device["label"] or DEVICE_LABELS.get(name, name)
        state = "swap" if filesystem == "swap" else "unmounted"
        entry = cell(label, f"{size(device['size'])} {state}").ljust(COLUMN_WIDTH)
        volumes.append(tint(entry, "accent" if state == "swap" else "muted"))
    return disks + volumes


if __name__ == "__main__":
    if "--pool" in sys.argv:
        print(pool_status())
        sys.exit()
    try:
        entries = storage_cells()
    except (subprocess.SubprocessError, OSError, ValueError, KeyError):
        print(badge("Storage inventory unavailable", "warning"))
    else:
        for start in range(0, len(entries), 2):
            row = entries[start : start + 2]
            print("".join(row).rstrip())
