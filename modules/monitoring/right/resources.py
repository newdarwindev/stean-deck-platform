"""Read Conky's console stream and populate a small, clearly scoped system model."""

from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import sys
import time

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parents[1] / "desktop/target"))
from metrics import HOST, run, sample

FIELDS = (
    "cpu",
    "mem",
    "used",
    "total",
    "disk",
    "free",
    "capacity",
    "uptime",
    "load",
    "procs",
    "running",
    "rx",
    "tx",
    "read",
    "write",
    "top",
    "top_cpu",
    "resident",
    "rss",
    "next",
    "next_cpu",
    "secondary",
    "rss2",
)


def parse(line):
    head, *fields = [v.strip() for v in line.split("|")]
    if head != "STEAN" or len(fields) != len(FIELDS):
        raise ValueError("Incomplete Conky sample")
    values = dict(zip(FIELDS, fields))
    for field in ("cpu", "mem", "disk"):
        pct = round(float(values[field].removesuffix("%")))
        if not 0 <= pct <= 100:
            raise ValueError("Bad Conky percentage")
        values[field] = pct
    return values


def density(mode, width, height):
    if mode in ("compact", "expanded"):
        return mode
    return "compact" if width < 1280 or height < 1000 else "expanded"


def tone_for(value, warning=80, urgent=95):
    if value is None:
        return "muted"
    return "danger" if value >= urgent else "warning" if value >= warning else "live"


def storage(devices):
    groups = []
    for dev in devices:
        if dev.get("type") not in ("disk", "rom"):
            continue
        partitions = dev.get("children") or [dev]
        mounts = [
            mount
            for part in partitions
            for mount in part.get("mountpoints", [])
            if mount
        ]
        label = (
            f"{dev['name']}   {dev['size'] / 1024**3:.1f} GiB"
            if dev["size"] >= 1024**3
            else dev["name"]
        )
        groups.append((label, ", ".join(mounts) if mounts else "unmounted"))
    return groups


def host_data(path=HOST, now=None):
    try:
        data = json.loads(path.read_text())
        if not 0 <= (time.time() if now is None else now) - data["checked"] < 70:
            return [("Host feed", "stale", "warning")]
        gpu = data.get("runtime", {}).get("gpu")
        jobs = data.get("runtime", {}).get("runnerVMs")
        rows = [
            (
                "Runspindle VMs",
                str(jobs) if jobs is not None else "unavailable",
                "accent",
            )
        ]
        if gpu:
            rows.extend(
                [
                    (
                        "GPU",
                        f"{gpu['load']}%  ·  {gpu['temperature']}°C",
                        tone_for(gpu["temperature"], 75, 90),
                    ),
                    ("VRAM", f"{gpu['usedMiB']:,} / {gpu['totalMiB']:,} MiB", "muted"),
                ]
            )
        else:
            rows.append(("GPU", "unavailable", "muted"))
        pool = data["poolDataPercent"]
        rows.append(("Thin pool", f"{pool:.1f}% used", tone_for(pool, 90, 95)))
        for name, key, low in (
            ("Host root", "rootFreeBytes", 30),
            ("Stean volume", "dataFreeBytes", 90),
            ("Pool reserve", "thinFreeBytes", 100),
        ):
            free = data[key] / 1024**3
            rows.append(
                (name, f"{free:.1f} GiB free", "live" if free >= low else "warning")
            )
        return rows
    except (OSError, ValueError, KeyError, TypeError):
        return [("Host feed", "unavailable", "muted")]


def left_data():
    try:
        data = json.loads(Path("/var/lib/stean-health/health.json").read_bytes())
        age = (
            datetime.now(timezone.utc) - datetime.fromisoformat(data["checked"])
        ).total_seconds()
        if not 0 <= age < 120:
            return [("Storage", "stale", "warning")]
        ready = data.get("s3") == "Verified signed object read"
        rows = [
            (
                "S3 object",
                "verified" if ready else "unavailable",
                "live" if ready else "warning",
            )
        ]
        for queue, prefix in (
            ("ingestionQueue", "Collector"),
            ("sourceQueue", "Source"),
        ):
            item = data.get(queue) or {}
            for name, stream in [
                ("chat", item),
                ("diagnostics", item.get("diagnostics") or {}),
            ]:
                pct = stream.get("percent")
                rows.append(
                    (
                        prefix + " · " + name,
                        "unavailable" if pct is None else f"{pct:.1f}% full",
                        tone_for(pct, 70, 95),
                    )
                )
        return rows
    except (OSError, KeyError, ValueError, TypeError):
        return [("Storage", "unavailable", "muted")]


def snapshot():
    data = sample(local=True)
    role = socket.gethostname().split(".")[0]
    output = run("lsblk", "-b", "-J", "-o", "NAME,SIZE,TYPE,MOUNTPOINTS")
    disks = storage(json.loads(output)["blockdevices"]) if output else []
    info = [
        ("Memory available", f"{data['availableMiB']:,} MiB", tone_for(data["memory"])),
        (
            "CPU sensor",
            str(data["temperature"]) + "°C" if data["temperature"] else "unavailable",
            tone_for(data["temperature"], 80, 90),
        ),
        ("SMART", "unavailable", "muted"),
    ]
    usb = Path("/sys/bus/usb/devices")
    if usb.is_dir():
        count = sum((p / "idVendor").exists() for p in usb.glob("*-*"))
        info.append(("USB devices", str(count), "muted"))
    else:
        info.append(("USB devices", "unavailable", "muted"))
    pods = data["pods"]
    status = (
        "Ready"
        if data["node"]
        else "not ready"
        if data["node"] is False
        else "unavailable"
    )
    services = [
        ("K3s node", status, "live" if data["node"] else "warning"),
        (
            "Pods",
            "%d / %d ready" % tuple(pods) if pods else "unavailable",
            "live" if pods and pods[0] == pods[1] else "warning",
        ),
    ]
    if role == "right":
        for label, k in (("Nested QEMU", "qemu"), ("Active slots", "slots")):
            value = data.get(k)
            services.append(
                (label, str(value) if value is not None else "unavailable", "accent")
            )
        for label, k in (("Docker", "docker"), ("Rootless Podman", "podman")):
            value = data[k]
            services.append(
                (
                    label,
                    f"{len(value)} running" if value is not None else "unavailable",
                    "live" if value else "warning",
                )
            )
    else:
        services.append(
            (
                "Langfuse",
                "ready" if data["langfuse"] else "unavailable",
                "live" if data["langfuse"] else "warning",
            )
        )
    return dict(
        **data,
        info=info,
        services=services,
        disks=[(*r, "muted") for r in disks],
        extra=host_data() if role == "right" else left_data(),
    )
