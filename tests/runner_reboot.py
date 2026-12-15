"""Exercise a pending runner reservation through a full reboot of the right guest."""

import json
import shlex
import subprocess
import sys
import time

from acceptance import ROOT, guest

CLI = "sudo python3 /opt/stean/modules/runner/dispatcher.py "
BOOT = "cat /proc/sys/kernel/random/boot_id"
CHECK = (
    (ROOT / "tests/guest_runner.py")
    .read_bytes()
    .split(b'if __name__ == "__main__":')[0]
)


def probe(code, job):
    return json.loads(
        guest(
            "right",
            "sudo python3 - " + shlex.quote(json.dumps(job)),
            CHECK + b"\njob = json.loads(sys.argv[1])\n" + code,
        )
    )


def reconnect(previous):
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        try:
            boot = guest("right", BOOT)
            if boot and boot != previous:
                return boot
        except subprocess.CalledProcessError:
            pass
        time.sleep(2)
    raise RuntimeError("Right guest never returned with a new boot identity")


def verify():
    before = guest("right", BOOT)
    job = json.loads(guest("right", CLI + "submit hold --slot 0"))
    print(
        f"Waiting for reservation {job['resource_id']} from boot {before}",
        file=sys.stderr,
        flush=True,
    )
    try:
        started = probe(b"print(json.dumps(wait(lambda: ready(job), 45)))", job)
        try:
            guest("right", "sudo systemctl reboot --no-block")
        except subprocess.CalledProcessError:
            pass
        after = reconnect(before)
        resume = probe(b"print(json.dumps(wait(lambda: ready(job), 55)))", job)
        assert started["id"] == resume["id"] == job["resource_id"]
        assert started["requested_job"] == resume["requested_job"] == job["job_id"]
        assert (
            started["details"]["run_id"] == resume["details"]["run_id"] == job["run_id"]
        )
        assert resume["phase"] == "assigned"
    except BaseException:
        try:
            guest("right", CLI + f"cancel {job['job_id']}")
        except subprocess.CalledProcessError:
            print(
                f"Could not cancel job {job['job_id']} during recovery",
                file=sys.stderr,
                flush=True,
            )
        raise
    guest("right", CLI + f"cancel {job['job_id']}")
    result = probe(b'print(json.dumps(completed(job, "cancelled", "pass")))', job)
    assert result["events"].count("assigned") >= 2
    return {"initialBoot": before, "recoveredBoot": after, "job": result}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
