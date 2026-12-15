"""Sample the dedicated Deck filesystem and its physical LVM pool on the Kali host."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

GIB = 1024**3


def latch(previous, free, now):
    result = {}
    for name, threshold in (("warning", 90 * GIB), ("urgent", 85 * GIB)):
        entry = previous.get(name, {})
        active = entry.get("active", False)
        since = entry.get("aboveSince")
        if free <= threshold:
            active, since = True, None
        elif active:
            if since is None:
                since = now
            if now - since >= 300:
                active, since = False, None
        result[name] = dict(active=active, aboveSince=since)
    return result


def gpu_values(line):
    values = [int(field.strip()) for field in line.strip().split(",")]
    if len(values) != 4 or not 0 <= values[0] <= 100 or not 0 <= values[1] <= values[2]:
        raise ValueError("Unexpected GPU counters")
    return dict(zip(("load", "usedMiB", "totalMiB", "temperature"), values))


def runtime():
    """Publish only measured counts. No host job or repository names enter the lab."""
    result = {}
    try:
        result["gpu"] = gpu_values(
            subprocess.check_output(
                [
                    "nvidia-smi",
                    "--id=0",
                    "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ],
                timeout=3,
                text=True,
                stderr=subprocess.DEVNULL,
            )
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    try:
        units = subprocess.check_output(
            [
                "systemctl",
                "--plain",
                "--no-legend",
                "list-units",
                "--state=running",
                "runspindle-vm-*.service",
            ],
            timeout=2,
            text=True,
        )
        result["runnerVMs"] = sum(
            line.strip().startswith("runspindle-vm-") for line in units.splitlines()
        )
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        result["cpuTemperature"] = max(
            int((sensor / "temp").read_text()) // 1000
            for sensor in Path("/sys/class/thermal").glob("thermal_zone*")
            if (sensor / "type").read_text().strip() == "x86_pkg_temp"
        )
    except (OSError, ValueError):
        pass
    return result


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/hypervisor"))
    from guest import STATE, PROFILE, ssh

    path = STATE / "host-capacity.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    last_sent = 0
    while True:
        now = time.time()
        report = json.loads(
            subprocess.check_output(
                [
                    "sudo",
                    "-n",
                    "lvs",
                    PROFILE["host"]["pool"],
                    "--reportformat",
                    "json",
                    "--units",
                    "b",
                    "--nosuffix",
                    "-o",
                    "lv_size,data_percent,metadata_percent",
                ],
                timeout=4,
            )
        )
        pool = report["report"][0]["lv"][0]
        used = float(pool["data_percent"])
        free_pool = float(pool["lv_size"]) * (1 - used / 100)
        free_fs = shutil.disk_usage(STATE).free
        # A missed interval breaks the continuous recovery period.
        alerts = previous.get("latch", {})
        if not 0 <= now - previous.get("checked", 0) <= 12:
            alerts = {k: dict(v, aboveSince=None) for k, v in alerts.items()}
        current = dict(
            checked=now,
            poolDataPercent=used,
            poolMetadataPercent=float(pool["metadata_percent"]),
            rootFreeBytes=shutil.disk_usage("/").free,
            thinFreeBytes=int(free_pool),
            dataFreeBytes=free_fs,
            latch=latch(alerts, min(free_fs, free_pool), now),
        )
        current["runtime"] = (
            runtime() if now - last_sent >= 25 else previous.get("runtime", {})
        )
        data = json.dumps(current).encode()
        tmp = path.with_suffix(".new")
        tmp.write_bytes(data)
        tmp.replace(path)
        if now - last_sent >= 25:
            try:
                ssh(
                    PROFILE["roles"]["right"]["ssh"],
                    "sudo install -d -m 0755 -o deck -g deck /var/lib/stean-host-capacity && cd /var/lib/stean-host-capacity && umask 022 && cat > sample.new && mv -fT sample.new sample.json",
                    input=data,
                    timeout=5,
                )
                last_sent = now
            except (OSError, subprocess.SubprocessError):
                pass
        previous = current
        time.sleep(5)


if __name__ == "__main__":
    main()
