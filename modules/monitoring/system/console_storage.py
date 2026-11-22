"""Group kernel block devices and their filesystems by major and minor number."""

import json
import os
from pathlib import Path
import subprocess

from storage import GIB


def read_json(*args):
    return json.loads(subprocess.check_output(args, text=True, timeout=4))


def volume_line(device, target, depth):
    name = "  " * depth + device["name"]
    try:
        fs = os.statvfs(target) if target else None
    except OSError:
        fs = None
    if fs and fs.f_blocks:
        used = fs.f_blocks - fs.f_bfree
        usable = used + fs.f_bavail
        percent = 100 * used / usable if usable else 100
        alert = " URGENT" if percent >= 95 else " WARNING" if percent >= 90 else ""
        return f"{name} {target} {int(percent)}%{alert}"
    if device["fstype"] == "swap":
        return f"{name} swap"
    if device["type"] == "disk" and device.get("children"):
        return f"{name} {float(device['size']) / GIB:.1f} GiB"
    return f"{name} {target or 'unmounted'}"


def volumes(devices, mounts, depth=0, seen=None):
    if seen is None:
        seen = set()
    for device in devices:
        key = device["maj:min"]
        if key in seen:
            continue
        seen.add(key)
        visible = device["type"] not in ("loop", "rom") or key in mounts
        if visible:
            yield volume_line(device, mounts.get(key), depth)
        yield from volumes(device.get("children", []), mounts, depth + visible, seen)


def main():
    try:
        disks = read_json("lsblk", "-Jb", "-o", "NAME,TYPE,SIZE,MAJ:MIN,FSTYPE")
        filesystems = read_json("findmnt", "-Jkl", "-o", "TARGET,MAJ:MIN")
    except (OSError, subprocess.SubprocessError, ValueError):
        print("Block devices unavailable")
    else:
        mounts = {}
        for row in sorted(
            filesystems["filesystems"],
            key=lambda row: (len(row["target"]), row["target"]),
        ):
            mounts.setdefault(row["maj:min"], row["target"])
        print("\n".join(volumes(disks["blockdevices"], mounts)))
    usb = []
    for product in sorted(Path("/sys/bus/usb/devices").glob("*/product")):
        try:
            usb.append(product.read_text().strip())
        except OSError:
            continue
    print("USB  " + (", ".join(usb) if usb else "No USB devices"))


if __name__ == "__main__":
    main()
