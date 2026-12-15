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
