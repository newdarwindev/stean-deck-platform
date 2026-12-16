"""Read-only data readers for the pane layout from the packaged STRIX OBSERVE."""

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "desktop/target"), str(ROOT / "monitoring")]
from metrics import HOST, host_sample, is_ready, run, sample
from terminal_view import watch, AMBER, GREEN, MUTED, PURPLE, RED, tone
import journal_view
import fleet


def system(names, user=False):
    command = ["systemctl"] + (["--user"] if user else [])
    response = run(*command, "show", "--property=ActiveState", "--value", *names)
    states = (response or "").split()
    return dict(
        zip(names, states if len(states) == len(names) else ["unknown"] * len(names))
    )


def services(view, items):
    for name, state in items.items():
        view.pair(
            name,
            state,
            GREEN if state == "active" else RED if state == "failed" else AMBER,
        )


def cluster():
    data = sample(local=True)
    return dict(
        node=data["local"]["node"],
        pods=data["local"]["pods"],
        usage=data,
        stamp=datetime.fromtimestamp(
            time.time() - data["sampleAge"], timezone.utc
        ).strftime("%H:%M:%S UTC"),
    )


def draw_cluster(view, data):
    node = (data.get("node") or "").split()
    usage = data["usage"]
    ready = node[1] if len(node) > 1 else "unavailable"
    name = node[0] if node else "node"
    view.pair(
        f"K3s · {name}   {ready}     {usage['availableMiB']:,} MiB available",
        data.get("stamp", ""),
        GREEN if ready == "Ready" else AMBER,
    )
    if not data["pods"]:
        view.line("No current pod sample", AMBER)
        return
    rows = []
    for name, count, status in data["pods"]:
        healthy = is_ready((name, count, status))
        rows.append((name, count, status, healthy))
    rows.sort(key=lambda row: row[3])
    if len(rows) > view.height - 1 and view.width >= 72:
        size = (view.width - 5) // 2
        for i in range(0, len(rows), 2):
            pair = rows[i : i + 2]
            left, right = (
                [(name[: size - 8] + "  " + count) for name, count, _, _ in pair] + [""]
            )[:2]
            view.pair(left, right, GREEN if all(row[3] for row in pair) else AMBER)
    else:
        for name, count, status, healthy in rows:
            view.pair(name, f"{count}   {status}", GREEN if healthy else AMBER)


def docker():
    data = sample(local=True)
    return dict(
        rows=data["local"]["docker"], slots=data["local"]["units"], vms=data["qemu"]
    )


def podman():
    data = sample(local=True)
    return dict(
        rows=data["local"]["podman"],
        pods=data["local"]["podmanPods"],
        host=data.get("host"),
    )


def render_containers(view, data):
    if not data["rows"]:
        view.line(
            "Engine unavailable" if data["rows"] is None else "No containers", AMBER
        )
        return
    for name, state, status, image in data["rows"][: max(1, view.height - 4)]:
        view.pair(name, state, GREEN if state.lower() == "running" else AMBER)
        if view.height >= 6:
            view.pair(image.rsplit("/", 1)[-1], status, MUTED)


def draw_docker(view, data):
    render_containers(view, data)
    if view.height > 6:
        view.line()
    view.pair(
        "Nested QEMU · guest",
        str(data["vms"]) if data["vms"] is not None else "unavailable",
        PURPLE,
    )
    services(view, data["slots"])


def draw_podman(view, data):
    render_containers(view, data)
    host = data.get("host") or {}
    if view.height >= 6:
        view.pair("Podman pods", str(data["pods"]) if data["pods"] is not None else "–")
    if view.height > 7:
        view.line()
    gpu = host.get("gpu")
    if gpu:
        view.pair(
            "Strix GPU",
            f"{gpu['load']}%   {gpu['temperature']}°C",
            tone(gpu["temperature"], 75, 90),
        )
        if view.height >= 5:
            view.pair("VRAM", f"{gpu['usedMiB']:,}/{gpu['totalMiB']:,} MiB")
    else:
        view.pair("Strix GPU", "unavailable", AMBER)
    value = host.get("runnerVMs")
    view.pair("Runspindle VMs", str(value) if value is not None else "–", PURPLE)


def system_units():
    items = system(
        [
            "k3s",
            "docker",
            "stean-source-forward",
            "stean-mock-llm",
            "stean-usage.timer",
            "stean-journal.timer",
            "ssh",
            "xrdp",
        ]
    )
    items.update(runner_inventory())
    return items


def runner_inventory():
    """Expose the live runner repository and completion in the compact overview."""
    script = ROOT / "modules/runner/view.py"
    jobs = run(sys.executable, str(script), timeout=3)
    repositories = run(sys.executable, str(script), "--repositories", timeout=3)
    if not jobs or not repositories:
        return {}
    repository = next(
        (
            line.split()[0]
            for line in repositories.splitlines()
            if line.strip() and "repositories checked" not in line
        ),
        None,
    )
    completed = next(
        (line.strip() for line in jobs.splitlines() if " completed " in line), None
    )
    if not repository or not completed:
        return {}
    status = completed.split("completed", 1)[1].strip()
    return {repository: "completed " + status}


def user_units():
    items = system(
        [
            "stean-fixture",
            "stean-shell",
            "stean-metrics",
            "stean-monitor-tmux",
            "stean-ui",
        ],
        True,
    )
    try:
        slots = fleet.slots(fleet.get("/snapshot"))
    except (KeyError, ValueError, TypeError, OSError):
        slots = ["Slot association unavailable"]
    return items, slots


def draw_user(view, data):
    units, slots = data
    services(view, units)
    if view.height >= 9:
        view.line()
    for row in slots:
        view.line(row, AMBER if "unverified" in row or "unavailable" in row else PURPLE)


def storage():
    disks = run("lsblk", "-b", "-o", "NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS", "-J")
    return dict(
        usage=shutil.disk_usage("/"),
        devices=json.loads(disks)["blockdevices"] if disks else [],
    )


def draw_storage(view, data):
    usage = data["usage"]
    pct = round(usage.used * 100 / usage.total)
    view.pair(
        "Guest root  /",
        f"{usage.free / 1024**3:.1f} GiB free   {pct}% used",
        tone(pct, 90, 95),
    )
    for disk in data["devices"]:
        if disk["type"] == "loop":
            continue
        view.pair(
            disk["name"] + "   " + disk["type"], f"{disk['size'] / 1024**3:.1f} GiB"
        )
        for part in disk.get("children", []):
            mounts = (
                ", ".join(m for m in part.get("mountpoints", []) if m) or "unmounted"
            )
            view.pair(
                "  " + part["name"] + "   " + (part.get("fstype") or "no filesystem"),
                mounts,
                MUTED,
            )


def pool():
    return json.loads(HOST.read_bytes()) if host_sample() is not None else None


def draw_pool(view, data):
    if not data or not 0 <= time.time() - data["checked"] < 70:
        view.line("Host capacity sample stale or unavailable", AMBER)
        return
    for label, key, floor in (
        ("Root", "rootFreeBytes", 30),
        ("Stean filesystem", "dataFreeBytes", 90),
        ("Shared thin pool", "thinFreeBytes", 100),
    ):
        free = data[key] / 1024**3
        view.pair(label, f"{free:,.1f} GiB free", GREEN if free >= floor else AMBER)
    for label, key in (
        ("Pool utilization", "poolDataPercent"),
        ("Pool metadata", "poolMetadataPercent"),
    ):
        view.pair(label, f"{data[key]:.1f}%", tone(data[key], 90, 95))
    view.line(
        "Sampled "
        + datetime.fromtimestamp(data["checked"], timezone.utc).strftime(
            "%H:%M:%S UTC"
        ),
        MUTED,
    )


def block_io():
    activity = {}
    for line in Path("/proc/diskstats").read_text().splitlines():
        fields = line.split()
        if fields[2].startswith(("vd", "sd")) and fields[2][-1].isalpha():
            activity[fields[2]] = (int(fields[5]), int(fields[9]))
    return time.monotonic(), activity


def throughput():
    stamp, totals = block_io()
    before = getattr(throughput, "last", None)
    throughput.last = stamp, totals
    rates = {}
    if before and stamp > before[0]:
        for name, values in totals.items():
            if name in before[1]:
                rates[name] = [
                    (a - b) * 512 / 1024 / (stamp - before[0])
                    for a, b in zip(values, before[1][name])
                ]
    return rates


def draw_io(view, rates):
    if not rates:
        view.line("Measuring read and write rates…", MUTED)
    for disk, (read, write) in rates.items():
        view.pair(disk + "  ·  read", f"{read:,.1f} KiB/s", GREEN)
        view.pair(disk + "  ·  write", f"{write:,.1f} KiB/s", PURPLE)


def draw_logs(view, records):
    if not records:
        view.line("No matching events this boot", MUTED)
    for stamp, unit, priority, event in records[-view.height :]:
        color = (
            RED
            if priority in ("EMERG", "ALERT", "CRIT", "ERROR")
            else AMBER
            if priority == "WARN"
            else MUTED
        )
        view.line(f"{stamp}   {priority:<6}   {unit:<22}  {event}", color)


if __name__ == "__main__":
    collect, draw, interval = {
        "cluster": (cluster, draw_cluster, 5),
        "docker": (docker, draw_docker, 5),
        "podman": (podman, draw_podman, 5),
        "system": (system_units, services, 5),
        "user": (user_units, draw_user, 5),
        "filesystem": (storage, draw_storage, 15),
        "pool": (pool, draw_pool, 15),
        "io": (throughput, draw_io, 5),
        "system-log": (journal_view.sample, draw_logs, 12),
        "user-log": (lambda: journal_view.sample(True), draw_logs, 12),
    }[sys.argv[1]]
    watch(collect, draw, interval)
