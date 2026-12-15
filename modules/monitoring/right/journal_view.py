"""A read-only projection of the right guest's two journals, bounded to this boot."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

OUTPUT = Path("/run/stean-journal/events.json")
SYSTEM_UNITS = (
    "k3s",
    "docker",
    "sdp-slot@0",
    "sdp-slot@2",
    "stean-mock-llm",
    "stean-source-forward",
    "stean-usage",
)
USER_UNITS = (
    "stean-shell",
    "stean-metrics",
    "stean-ui",
    "stean-monitor-tmux",
    "stean-fixture",
)
PRIORITIES = ("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE", "INFO", "DEBUG")
EVENTS = (
    ("STEAN_JOB_PASS", "Nested job passed"),
    ("STEAN_JOB_FAIL", "Nested job failed"),
    ("COMPACT compactRev", "Database maintenance started"),
    ("COMPACT deleted", "Old revisions compacted"),
    ("COMPACT compacted", "Revision compaction complete"),
    ("ClusterIP allocator", "Service IP allocation updated"),
    ("Started ", "Unit started"),
    ("Starting ", "Unit starting"),
    ("Stopping ", "Unit stopping"),
    ("Stopped ", "Unit stopped"),
    ("Deactivated successfully", "Unit deactivated"),
    ("Scheduled restart", "Restart scheduled"),
    ("Consumed ", "Resource summary"),
    ("Listening", "Listener ready"),
    ("Restoring ", "Desktop recovery"),
    ("DeprecationWarning", "Deprecated desktop API"),
    ("at-spi", "Accessibility bus"),
    ("Traceback", "Python exception"),
    ("permission denied", "Access denied"),
    ("Connection refused", "Connection refused"),
    ("timed out", "Timeout"),
    ("Failed", "Operation failed"),
    ("error", "Error"),
    ("warning", "Warning"),
)


def project(record, user=False):
    names = ("USER_UNIT", "_SYSTEMD_USER_UNIT") if user else ("UNIT", "_SYSTEMD_UNIT")
    allowed = USER_UNITS if user else SYSTEM_UNITS
    name = next(
        (
            record.get(k)
            for k in names
            if record.get(k) in {u + ".service" for u in allowed}
        ),
        None,
    )
    if not name:
        return None
    stamp = datetime.fromtimestamp(
        int(record["__REALTIME_TIMESTAMP"]) / 1e6, timezone.utc
    )
    message = str(record.get("MESSAGE", ""))[:2048]
    event = next(
        (v for text, v in EVENTS if text.casefold() in message.casefold()),
        "Service event",
    )
    # Only export the known subsystem, event class and numeric receipt. The
    # original journal remains protected by the guest's usual access policy.
    number = re.search(r"\bCOMPACT compacted from (\d{1,14}) to (\d{1,14})", message)
    if number:
        event += f"  {number[1]} → {number[2]}"
    priority = int(record.get("PRIORITY", 6))
    return [
        stamp.strftime("%m-%d %H:%M:%S"),
        name.removesuffix(".service"),
        PRIORITIES[priority] if 0 <= priority <= 7 else "–",
        event,
    ]


def current_journal(machine, user, uid, roots):
    if not re.fullmatch("[a-f0-9]{32}", machine):
        raise ValueError("Unexpected guest journal identity")
    filename = f"user-{uid}.journal" if user else "system.journal"
    for root in roots:
        path = root / machine / filename
        if path.is_file():
            return path
    raise FileNotFoundError("No current journal segment")


def read(user=False):
    cmd = ["journalctl", "-b", "--no-pager", "--quiet", "--lines=50", "--output=json"]
    # Broad -b searches opened every archived user segment on each tick. Stay
    # on the current machine's active file and pick up rotations on the next tick.
    path = current_journal(
        Path("/etc/machine-id").read_text().strip(),
        user,
        os.getuid(),
        [Path("/var/log/journal"), Path("/run/log/journal")],
    )
    cmd.extend(
        [
            "--file",
            str(path),
            "--output-fields=USER_UNIT,UNIT,_SYSTEMD_USER_UNIT,_SYSTEMD_UNIT,PRIORITY,MESSAGE",
        ]
    )
    for unit in USER_UNITS if user else SYSTEM_UNITS:
        cmd.extend(["--user-unit" if user else "--unit", unit + ".service"])
    raw = subprocess.check_output(cmd, timeout=5, stderr=subprocess.DEVNULL)
    return [
        item for line in raw.splitlines() if (item := project(json.loads(line), user))
    ]


def sample(user=False):
    if user:
        return read(True)
    result = json.loads(OUTPUT.read_bytes())
    if not 0 <= time.time() - result["checked"] <= 45:
        raise ValueError("Expired journal sample")
    return result["records"]


def publish():
    if socket.gethostname() != "right" or os.getuid() != 0:
        sys.exit("Only the dedicated guest service can publish journal summaries")
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_text(json.dumps({"records": read(), "checked": time.time()}))
    tmp.chmod(0o640)
    tmp.replace(OUTPUT)


if __name__ == "__main__":
    publish()
