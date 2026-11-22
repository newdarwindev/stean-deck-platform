"""Qualify live QEMU lifecycle, persisted association and read-only runner interfaces."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

CODE = Path("/opt/stean/modules/runner")
sys.path.insert(0, str(CODE))
import ledger
from view import get

DISPATCH = ["python3", str(CODE / "dispatcher.py")]


def wait(predicate, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except OSError:
            pass
        time.sleep(0.25)
    raise AssertionError("Timed out waiting for " + predicate.__name__)


def submit(kind, slot):
    return json.loads(
        subprocess.check_output(DISPATCH + ["submit", kind, "--slot", str(slot)])
    )


def current(job):
    with ledger.connect() as db:
        return ledger.get_resource(db, job["slot"])


def active(job):
    state = get(f"/slots/{job['slot']}")
    row = current(job)
    if (
        state["ActiveState"] == "active"
        and state["resource_id"] == job["resource_id"]
        and row["phase"] == "assigned"
    ):
        assert Path(row["details"]["overlay"]).is_file()
        assert Path("/sys/class/net", row["details"]["tap"]).exists()
        return row


def ready(job):
    row = active(job)
    if row:
        serial = Path(row["details"]["overlay"]).with_name("serial.log")
        if serial.is_file() and all(
            f"STEAN {job['resource_id']} {result}" in serial.read_text(errors="replace")
            for result in ("disk pass", "canaries blocked")
        ):
            return row


def completed(job, conclusion, disk=None):
    def destroyed():
        row = current(job)
        if row and row["id"] == job["resource_id"] and row["phase"] == "destroyed":
            return row

    row = wait(destroyed)
    details = row["details"]
    assert details["conclusion"] == conclusion, details
    assert not Path(details["overlay"]).exists()
    assert not Path(f"/sys/class/net/sdpjob{job['slot']}").exists()
    if disk:
        assert details["disk"] == disk and details["canaries"] == "blocked", details
    identity = get(f"/jobs/{job['job_id']}")
    assert identity["run_id"] == job["run_id"] and identity["conclusion"] == conclusion
    runner = get(f"/runners/{identity['runner_id']}")
    assert runner["name"] == identity["runner_name"] == row["runner_name"]
    with ledger.connect() as db:
        events = db.execute(
            "SELECT kind FROM events WHERE resource=? ORDER BY id", (row["id"],)
        ).fetchall()
    assert events[0]["kind"] == "reserved" and events[-1]["kind"] == "destroyed"
    return {
        **job,
        "conclusion": conclusion,
        "disk": details["disk"],
        "canaries": details["canaries"],
        "events": [event["kind"] for event in events],
    }


def operator_view():
    output = subprocess.check_output(
        ["runuser", "-u", "operator", "--", "python3", str(CODE / "view.py"), "--json"]
    )
    return {row["slot"]: row for row in json.loads(output)}


def qualify():
    # Writable flag must not activate slot 2. The deployed flag is preserved if it exists.
    own_flag = not ledger.LIGHT_SLOT.exists()
    if own_flag:
        ledger.LIGHT_SLOT.touch(mode=0o600)
    process = None
    try:
        assert get("/repositories")[0]["name"] == "stean/checks"
        unavailable = subprocess.check_output(
            [
                "runuser",
                "-u",
                "nobody",
                "--",
                "python3",
                str(CODE / "view.py"),
                "--json",
            ]
        )
        assert {row["state"] for row in json.loads(unavailable)} == {
            "unavailable ledger"
        }
        if own_flag:
            ledger.LIGHT_SLOT.chmod(0o666)
            assert get("/slots") == [0, 1]
            if current({"slot": 1}) is None:
                assert operator_view()[1]["state"] == "idle"
            ledger.LIGHT_SLOT.chmod(0o600)
        assert get("/slots") == [0, 1, 2]
        if current({"slot": 2}) is None:
            assert operator_view()[2]["state"] == "idle"
        base = ledger.ROOT / "image/base.raw"
        original = hashlib.sha256(base.read_bytes()).hexdigest()
        success = completed(submit("checksum", 0), "success", "pass")
        failure = completed(submit("checksum-failure", 1), "failure", "fail")
        process = submit("hold", 2)
        before = wait(lambda: ready(process))["details"]["instance_pid"]
        assigned = operator_view()[2]
        assert assigned["state"] == "assigned" and "cancellation" in assigned["job"]
        subprocess.run(["systemctl", "restart", "stean-runner"], check=True)

        def resumed():
            row = ready(process)
            return row if row and row["details"]["instance_pid"] != before else None

        after = wait(resumed, seconds=60)["details"]["instance_pid"]
        subprocess.run(DISPATCH + ["cancel", str(process["job_id"])], check=True)
        stopped = completed(process, "cancelled", "pass")
        assert hashlib.sha256(base.read_bytes()).hexdigest() == original
        return {
            "jobs": [success, failure, stopped],
            "resumedPids": [before, after],
            "baseImageSHA256": original,
        }
    finally:
        try:
            if process and current(process)["phase"] != "destroyed":
                subprocess.run(
                    DISPATCH + ["cancel", str(process["job_id"])], check=True
                )
                wait(lambda: current(process)["phase"] == "destroyed")
        finally:
            if own_flag:
                ledger.LIGHT_SLOT.unlink()


if __name__ == "__main__":
    print(json.dumps(qualify()))
