"""Read a target's own counters as operator. Optional host values are aggregate only."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import re
import sys
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import tempfile
from urllib.request import urlopen

HOST = Path("/var/lib/stean-host-capacity/sample.json")


def run(*args, timeout=4):
    try:
        return subprocess.check_output(
            args, text=True, stderr=subprocess.DEVNULL, timeout=timeout
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def counters():
    columns = list(
        map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9])
    )
    return sum(columns), columns[3] + columns[4]


def percent(first, second):
    total = second[0] - first[0]
    if total <= 0:
        return None
    return min(100, max(0, round((1 - (second[1] - first[1]) / total) * 100)))


def interval_cpu(runtime, now=None):
    """Measure over the last poll interval, outside the kubectl and engine probes."""
    start = counters()
    now = time.monotonic() if now is None else now
    path = runtime / "stean-workbench-cpu.json"
    previous = None
    try:
        previous = json.loads(path.read_text())
    except (OSError, ValueError):
        pass
    valid = (
        isinstance(previous, list)
        and len(previous) == 3
        and all(type(n) in (int, float) and n >= 0 for n in previous)
        and 0 <= now - previous[0] <= 40
        and previous[1] <= start[0]
        and previous[2] <= start[1]
    )
    if valid and now - previous[0] < 2:
        # Repeated readers do not reset the sampling window.
        return percent(previous[1:], start)
    try:
        with tempfile.NamedTemporaryFile("w", dir=runtime, delete=False) as out:
            json.dump([now, *start], out)
        os.replace(out.name, path)
    except OSError:
        pass
    if valid:
        return percent(previous[1:], start)
    time.sleep(0.3)
    return percent(start, counters())


def temperature(root=Path("/sys/class/thermal")):
    samples = []
    for sensor in root.glob("thermal_zone*"):
        try:
            if (sensor / "type").read_text().strip() in {
                "cpu-thermal",
                "x86_pkg_temp",
                "TCPU",
            }:
                value = int((sensor / "temp").read_text()) / 1000
                if 0 < value < 135:
                    samples.append(round(value))
        except (OSError, ValueError):
            continue
    return max(samples, default=None)


def memory():
    fields = {
        line.split()[0]: int(line.split()[1])
        for line in Path("/proc/meminfo").read_text().splitlines()
    }
    total = fields["MemTotal:"]
    available = fields["MemAvailable:"]
    return dict(
        memory=round(100 * (1 - available / total)),
        usedMiB=(total - available) // 1024,
        totalMiB=total // 1024,
        availableMiB=available // 1024,
    )


SLOTS = ("sdp-slot@0", "sdp-slot@2")
RUNTIME = Path("/run/user") / str(os.getuid())
CACHE = RUNTIME / "stean-metrics.json"
MAX_AGE = 18
PERIOD = 6


def cluster():
    # Discard completed and failed Job history from *current* readiness. Keep
    # pending pods and waiting reasons, including restarts and image failures.
    table = run(
        "kubectl",
        "--request-timeout=4s",
        "get",
        "nodes,pods",
        "-A",
        "-o",
        "custom-columns=KIND:.kind,NAME:.metadata.name,PHASE:.status.phase,"
        "READY:.status.conditions[?(@.type=='Ready')].status,"
        "CONTAINERS:.status.containerStatuses[*].ready,DESIRED:.spec.containers[*].name,"
        "WAITING:.status.containerStatuses[*].state.waiting.reason",
        "--no-headers",
        timeout=6,
    )
    node = None
    pods = []
    for line in (table or "").splitlines():
        fields = line.split()
        if len(fields) != 7:
            raise ValueError("Incomplete cluster projection")
        kind, name, phase, ready, containers, desired, reason = fields
        if kind == "Node":
            if node is not None:
                raise ValueError("Unexpected second cluster node")
            node = name + " " + ("Ready" if ready == "True" else "NotReady")
        elif kind == "Pod" and phase not in ("Succeeded", "Failed"):
            name = re.sub(r"-[a-z0-9]{8,10}-[a-z0-9]{5}$", "", name)
            count = containers.split(",").count("true")
            status = (
                reason
                if reason != "<none>"
                else "NotReady"
                if phase == "Running" and ready != "True"
                else phase
            )
            pods.append([name, f"{count}/{len(desired.split(','))}", status])
    return node, pods


def engine(kind):
    table = run(
        kind, "ps", "-a", "--format", "{{.Names}}|{{.State}}|{{.Status}}|{{.Image}}"
    )
    if table is None:
        return None
    return [line.split("|", 3) for line in table.splitlines() if line.count("|") == 3]


def is_ready(pod):
    _, count, status = pod
    ready, _, total = count.partition("/")
    return status == "Running" and ready == total and ready != "0"


def ready():
    try:
        with urlopen("https://localhost:8443/api/public/ready", timeout=2) as response:
            return response.status == 200 and bool(json.load(response))
    except (ValueError, OSError):
        return False


def host_sample(path=HOST):
    try:
        sample = json.loads(path.read_bytes())
        if 0 <= time.time() - sample["checked"] < 70:
            return sample["runtime"]
    except (KeyError, OSError, TypeError, ValueError):
        pass
    return None


def collect():
    role = socket.gethostname().split(".")[0]
    if role not in ("left", "right"):
        raise ValueError("Metrics are scoped to the two lab guests")
    os.environ.update(
        KUBECONFIG=str(Path.home() / ".kube/config"),
        K3S_CONFIG_FILE="/dev/null",
        XDG_RUNTIME_DIR=str(RUNTIME),
    )
    disk = shutil.disk_usage("/")
    data = dict(
        role=role,
        checked=time.monotonic(),
        temperature=temperature(),
        disk=round(100 * disk.used / disk.total),
        freeGiB=round(disk.free / 1024**3, 1),
        cpu=interval_cpu(RUNTIME),
        **memory(),
    )
    local = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        kube = pool.submit(cluster)
        if role == "left":
            data["langfuse"] = ready()
        if role == "right":
            docker = pool.submit(engine, "docker")
            podman = pool.submit(engine, "podman")
            entries = (
                run("systemctl", "show", *SLOTS, "--property=ActiveState", "--value")
                or ""
            ).split()
            data["slots"] = (
                entries.count("active") if len(entries) == len(SLOTS) else None
            )
            local["units"] = dict(
                zip(
                    SLOTS,
                    entries if data["slots"] is not None else ["unknown"] * len(SLOTS),
                )
            )
            processes = run("ps", "-eo", "comm=")
            data["qemu"] = (
                sum(
                    1
                    for row in processes.splitlines()
                    if row.strip().startswith("qemu-system")
                )
                if processes
                else None
            )
            for name, rows in [
                ("docker", docker.result()),
                ("podman", podman.result()),
            ]:
                local[name] = rows
                data[name] = (
                    None
                    if rows is None
                    else [row[0] for row in rows if row[1].lower() == "running"]
                )
            pods = run("podman", "pod", "ps", "-q")
            local["podmanPods"] = None if pods is None else len(pods.splitlines())
            data["host"] = host_sample()
        node, rows = kube.result()
        if node and node.split()[0] != role:
            raise ValueError("Unexpected cluster name")
        local.update(node=node, pods=rows)
        data["node"] = node.endswith(" Ready") if node else None
        data["pods"] = [sum(map(is_ready, rows)), len(rows)] if node and rows else None
    return {**data, "local": local}


def publish(data, path=CACHE):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        json.dump(data, out, separators=(",", ":"))
    os.replace(out.name, path)


def sample(path=CACHE, *, local=False):
    data = json.loads(path.read_bytes())
    if data["role"] != socket.gethostname().split(".")[0]:
        raise ValueError("Unexpected observer identity")
    age = time.monotonic() - data.pop("checked")
    if not 0 <= age < MAX_AGE:
        raise ValueError("Expired observer sample")
    data["sampleAge"] = round(age, 2)
    if not local:
        data.pop("local")
    return data


def watch():
    os.umask(0o077)
    with CACHE.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            before = time.monotonic()
            publish(collect())
            time.sleep(max(1, before + PERIOD - time.monotonic()))


if __name__ == "__main__":
    if sys.argv[1:] == ["--watch"]:
        watch()
    else:
        try:
            print(json.dumps(sample(), separators=(",", ":")))
        except (ValueError, TypeError, KeyError, OSError):
            sys.exit("Guest metrics are not current")
