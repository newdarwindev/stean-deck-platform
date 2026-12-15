"""Concise read-only live views for STRIX OBSERVE's Overview, Storage and Logs."""

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "desktop/target"), str(ROOT / "monitoring")]
from metrics import HOST, host_sample, memory, run, running
from terminal_view import watch, AMBER, GREEN, MUTED, PURPLE, RED, tone


def system(names, user=False):
    command = ["systemctl"] + (["--user"] if user else [])
    response = run(*command, "show", "--property=ActiveState", "--value", *names)
    states = (response or "").split()
    return dict(
        zip(names, states if len(states) == len(names) else ["unknown"] * len(names))
    )


def cluster():
    node = run("kubectl", "--request-timeout=2s", "get", "nodes", "--no-headers")
    response = run(
        "kubectl", "--request-timeout=2s", "get", "pods", "-A", "--no-headers"
    )
    pods = []
    for line in (response or "").splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[3] == "Completed":
            continue
        name = fields[1]
        if name.count("-") >= 2 and len(name.split("-")[-1]) == 5:
            name = name.rsplit("-", 2)[0]
        pods.append((name, fields[2], fields[3]))
    return dict(
        node=node,
        pods=pods,
        usage=memory(),
        services=system(
            [
                "k3s",
                "docker",
                "stean-source-forward",
                "stean-mock-llm",
                "stean-usage.timer",
            ]
        ),
    )


def services(view, items):
    for name, state in items.items():
        view.pair(
            name,
            state,
            GREEN if state == "active" else RED if state == "failed" else AMBER,
        )


def draw_cluster(view, data):
    view.section("STRIX OBSERVE   /   RIGHT")
    node = data.get("node")
    columns = node.split() if node else []
    view.pair(
        "K3s  ·  " + (columns[0] if columns else "node"),
        columns[1] if len(columns) > 1 else "unavailable",
        GREEN if len(columns) > 1 and columns[1] == "Ready" else AMBER,
    )
    usage = data["usage"]
    view.pair(
        "Available memory", f"{usage['availableMiB']:,} MiB", tone(usage["memory"])
    )
    view.line()
    view.section("KUBERNETES")
    if not data["pods"]:
        view.line("No current pod sample", AMBER)
    for name, count, status in data["pods"][: max(2, view.height - 14)]:
        healthy = status == "Running" and count.split("/")[0] == count.split("/")[-1]
        view.pair(
            name,
            count + "  " + ("ready" if healthy else status),
            GREEN if healthy else AMBER,
        )
    view.line()
    view.section("SYSTEM SERVICES")
    services(view, data["services"])
    view.line()
    view.line("Alt+2   Resources", MUTED)
    view.line("Alt+3   Repositories & Actions", MUTED)
    view.line("Alt+4   Engineering KPIs", MUTED)


def runtime():
    slots = system(["sdp-slot@0", "sdp-slot@2"])
    processes = run("ps", "-eo", "comm=")
    vms = (
        sum(line.strip().startswith("qemu-system") for line in processes.splitlines())
        if processes
        else None
    )
    return dict(
        docker=running("docker"),
        podman=running("podman"),
        slots=slots,
        vms=vms,
        user=system(["stean-fixture", "stean-shell", "stean-monitor-tmux"], True),
        host=host_sample(),
        updated=datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
    )


def draw_runtime(view, data):
    view.section("CONTAINERS")
    for engine, label in (("docker", "Docker"), ("podman", "Rootless Podman")):
        rows = data[engine]
        if rows:
            view.pair(label, rows[0], GREEN)
            for name in rows[1:3]:
                view.line(name)
        else:
            view.pair(label, "unavailable" if rows is None else "idle", AMBER)
    view.line()
    view.section("NESTED JOBS   /   LOCAL FIXTURE")
    view.pair(
        "QEMU guests",
        str(data["vms"]) if data["vms"] is not None else "unavailable",
        PURPLE,
    )
    services(view, data["slots"])
    view.line()
    view.section("USER SERVICES")
    services(view, data["user"])
    view.line()
    view.section("STRIX   /   PHYSICAL HOST")
    host = data.get("host") or {}
    gpu = host.get("gpu")
    if gpu:
        view.pair(
            "GPU",
            f"{gpu['load']}%   {gpu['temperature']}°C",
            tone(gpu["temperature"], 75, 90),
        )
        view.pair("GPU memory", f"{gpu['usedMiB']:,}/{gpu['totalMiB']:,} MiB")
    else:
        view.pair("GPU", "unavailable", AMBER)
    value = host.get("runnerVMs")
    view.pair(
        "Runspindle VMs", str(value) if value is not None else "unavailable", PURPLE
    )
    view.line()
    view.line("Sampled  " + data["updated"], MUTED)


def storage():
    usage = shutil.disk_usage("/")
    disks = run("lsblk", "-b", "-o", "NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS", "-J")
    host = None
    if host_sample() is not None:
        host = json.loads(HOST.read_text())
    activity = {}
    for line in Path("/proc/diskstats").read_text().splitlines():
        fields = line.split()
        if fields[2].startswith(("vd", "sd", "nvme")) and fields[2][-1].isalpha():
            activity[fields[2]] = (int(fields[5]), int(fields[9]))
    return dict(
        usage=usage,
        devices=json.loads(disks)["blockdevices"] if disks else [],
        host=host,
        time=time.monotonic(),
        activity=activity,
    )


previous = None


def draw_storage(view, data):
    global previous
    view.section("STORAGE   /   RIGHT")
    usage = data["usage"]
    pct = round(usage.used * 100 / usage.total)
    view.pair(
        "Guest root  /",
        f"{usage.free / 1024**3:.1f} GiB free   {pct}% used",
        tone(pct, 90, 95),
    )
    for disk in data["devices"]:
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
    view.line()
    view.section("BLOCK I/O   /   DELTA SINCE PREVIOUS SAMPLE")
    if previous and data["time"] - previous["time"] > 0:
        seconds = data["time"] - previous["time"]
        for disk, now in data["activity"].items():
            prior = previous["activity"].get(disk)
            if prior:
                read, write = [
                    (a - b) * 512 / 1024 / seconds for a, b in zip(now, prior)
                ]
                view.pair(disk, f"read {read:,.1f}    write {write:,.1f} KiB/s")
    else:
        view.line("Measuring…", MUTED)
    previous = data
    view.line()
    view.section("STRIX   /   PHYSICAL HOST")
    sample = data.get("host")
    if not sample:
        view.line("Host capacity sample stale or unavailable", AMBER)
        return
    for label, key, floor in (
        ("Root", "rootFreeBytes", 30),
        ("Stean filesystem", "dataFreeBytes", 90),
        ("Shared thin pool", "thinFreeBytes", 100),
    ):
        free = sample[key] / 1024**3
        view.pair(label, f"{free:,.1f} GiB free", GREEN if free >= floor else AMBER)
    for label, key in (
        ("Pool utilization", "poolDataPercent"),
        ("Pool metadata", "poolMetadataPercent"),
    ):
        view.pair(label, f"{sample[key]:.1f}%", tone(sample[key], 90, 95))


def journals():
    fields = ["--no-pager", "--no-hostname", "-o", "short-iso", "-n", "24"]
    return [
        run(
            "journalctl",
            *fields,
            "-u",
            "k3s",
            "-u",
            "docker",
            "-u",
            "sdp-slot*",
            "-u",
            "stean-*",
        ),
        run("journalctl", "--user", *fields, "-u", "stean-*"),
    ]


def draw_logs(view, samples):
    for title, lines in zip(
        ("SYSTEM JOURNAL   /   K3S · DOCKER · STEAN", "USER JOURNAL   /   STEAN"),
        samples,
    ):
        view.section(title)
        if lines is None:
            view.line("Journal unavailable", AMBER)
        else:
            for row in lines.splitlines()[-max(1, (view.height - 4) // 2) :]:
                text = (
                    row[11:19] + "  " + row.split(" ", 1)[-1]
                    if row[:2] == "20"
                    else row
                )
                view.line(
                    text,
                    AMBER
                    if any(w in text.lower() for w in ("error", "fail", "warn"))
                    else MUTED,
                )
        view.line()


if __name__ == "__main__":
    collect, draw = {
        "cluster": (cluster, draw_cluster),
        "runtime": (runtime, draw_runtime),
        "storage": (storage, draw_storage),
        "logs": (journals, draw_logs),
    }[sys.argv[1]]
    watch(collect, draw)
