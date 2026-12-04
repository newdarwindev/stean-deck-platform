"""Qualify the first workstation launch on the next host boot using a pinned receipt."""

import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
BOOT = Path("/proc/sys/kernel/random/boot_id")


def verify_mapping(event):
    if event["uptime"] < 900 or event["workspace"] != 3:
        raise ValueError("Early launch or incorrect host workspace")
    if event["focusBefore"] != event["focusAfter"]:
        raise ValueError("Host focus or active workspace changed during viewer launch")


def main(state, arm):
    request = state / "next-boot-verification.json"
    done = state / "next-boot-result.json"
    boot = BOOT.read_text().strip()
    if arm:
        data = (state / "acceptance.json").read_bytes()
        receipt = hashlib.sha256(data).hexdigest()
        assert (state / "receipts" / (receipt + ".json")).read_bytes() == data
        with request.open("x") as f:
            json.dump(dict(boot=boot, receipt=receipt), f)
        print("Armed next-boot verification against receipt", receipt)
        return
    if not request.exists() or done.exists():
        return
    record = json.loads(request.read_text())
    if record["boot"] == boot:
        return
    baseline = (state / "receipts" / (record["receipt"] + ".json")).read_bytes()
    assert hashlib.sha256(baseline).hexdigest() == record["receipt"]
    event = next(
        e
        for line in (state / "workspace-events.jsonl").read_text().splitlines()
        if (e := json.loads(line))["bootID"] == boot and e["event"] == "viewer-mapped"
    )
    verify_mapping(event)
    windows = [
        line.split(None, 3)
        for line in subprocess.check_output(["wmctrl", "-l"], text=True).splitlines()
        if line.endswith("Stean Deck · Workstation")
    ]
    assert len(windows) == 1 and windows[0][1] == "3", windows
    for attempt in range(3):
        result = subprocess.run(["make", "verify"], cwd=ROOT)
        if result.returncode == 0:
            break
        if attempt == 2:
            result.check_returncode()
        time.sleep(20)
    data = (state / "acceptance.json").read_bytes()
    now = json.loads(data)
    assert now["clusterUIDs"] == json.loads(baseline)["clusterUIDs"]
    with done.open("x") as f:
        json.dump(
            dict(
                launch=event,
                baseline=record["receipt"],
                receipt=hashlib.sha256(data).hexdigest(),
                clusterUIDs=now["clusterUIDs"],
                framebuffer=now["viewerFramebuffer"],
            ),
            f,
            indent=2,
        )


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "modules/hypervisor"))
    from guest import STATE

    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", action="store_true")
    args = ap.parse_args()
    with (STATE / "boot-verification.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        main(STATE, args.arm)
