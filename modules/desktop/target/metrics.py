"""Read a target's own counters as operator. Optional host values are aggregate only."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import tempfile
from urllib.request import urlopen

HOST = Path("/var/lib/stean-host-capacity/sample.json")


def run(*args):
    try:
        return subprocess.check_output(
            args, text=True, stderr=subprocess.DEVNULL, timeout=3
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


def running(kind):
    lines = run(kind, "ps", "--format", "{{.Names}}")
    return None if lines is None else lines.splitlines()


def cluster():
    data = run(
        "kubectl",
        "--request-timeout=2s",
        "get",
        "pods",
        "-A",
        "-o",
        "custom-columns=PHASE:.status.phase,READY:.status.conditions[?(@.type=='Ready')].status",
        "--no-headers",
    )
    if not data:
        return None
    rows = [line.split() for line in data.splitlines() if line.strip()]
    active = [row for row in rows if row[0] not in {"Succeeded", "Failed"}]
    return [sum(row[-1] == "True" for row in active), len(active)]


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


def sample():
    role = socket.gethostname().split(".")[0]
    os.environ.update(
        KUBECONFIG=str(Path.home() / ".kube/config"),
        K3S_CONFIG_FILE="/dev/null",
        XDG_RUNTIME_DIR=f"/run/user/{os.getuid()}",
    )
    disk = shutil.disk_usage("/")
    data = dict(
        role=role,
        temperature=temperature(),
        disk=round(100 * disk.used / disk.total),
        freeGiB=round(disk.free / 1024**3, 1),
        **memory(),
    )
    data["cpu"] = interval_cpu(Path(os.environ["XDG_RUNTIME_DIR"]))
    with ThreadPoolExecutor(max_workers=5) as pool:
        pods = pool.submit(cluster)
        node = pool.submit(
            run,
            "kubectl",
            "--request-timeout=2s",
            "get",
            "nodes",
            "-o",
            "jsonpath={.items[0].status.conditions[?(@.type=='Ready')].status}",
        )
        if role == "left":
            service = pool.submit(ready)
        if role == "right":
            docker = pool.submit(running, "docker")
            podman = pool.submit(running, "podman")
            slots = pool.submit(
                run,
                "systemctl",
                "show",
                "sdp-slot@0",
                "sdp-slot@2",
                "--property=ActiveState",
                "--value",
            )
        data["pods"] = pods.result()
        data["node"] = {"True": True, "False": False}.get(node.result())
        if role == "left":
            data["langfuse"] = service.result()
        if role == "right":
            entries = slots.result()
            data["slots"] = None if not entries else entries.split().count("active")
            processes = run("ps", "-eo", "comm=")
            data["qemu"] = (
                sum(
                    1 for row in processes.splitlines() if row.startswith("qemu-system")
                )
                if processes
                else None
            )
            data["docker"] = docker.result()
            data["podman"] = podman.result()
            data["host"] = host_sample()
    return data


if __name__ == "__main__":
    print(json.dumps(sample(), separators=(",", ":")))
