"""A guarded, interactive power-off for the enrolled RIGHT guest only."""

import json
import os
import pwd
import re
import select
import socket
import subprocess
import sys
import termios
import time
from pathlib import Path

READY = {"clear", "auth"}
RENDERERS = {
    "blender",
    "blender-bin",
    "cycles",
    "ffmpeg",
    "handbrakecli",
    "kdenlive_render",
    "luxcoreconsole",
    "melt",
    "povray",
    "render",
    "vray",
    "x264",
    "x265",
}
POWER_OFF = ["/usr/bin/systemctl", "--check-inhibitors=yes", "poweroff"]


def query(*args):
    return subprocess.check_output(
        args,
        timeout=4,
        text=True,
        stderr=subprocess.DEVNULL,
        env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
    ).strip()


def guest():
    """Check the actual machine and account before accessing either feature."""
    if (
        socket.gethostname().partition(".")[0] != "right"
        or pwd.getpwuid(os.geteuid()).pw_name != "operator"
        or not Path("/opt/stean/.persistent-workstation").is_file()
        or query("/usr/bin/systemd-detect-virt", "--vm") not in ("kvm", "qemu")
    ):
        raise ValueError("Not a managed RIGHT VM")
    soul = json.loads((Path.home() / "SOUL.animal.json").read_bytes())
    parent = soul["host"]["parent_host_id"]
    if (
        not re.fullmatch(r"[a-z0-9-]{1,40}", parent)
        or soul["host"]["hostname"] != "right"
        or soul["host_id"] != parent + "-right"
    ):
        raise ValueError("RIGHT identity mismatch")
    return soul["host_id"]


def busy(processes, load, cpus):
    """Conservative signals. A quiet snapshot alone never authorizes power-off."""
    if not processes or not cpus or load >= 0.85 * cpus:
        return True
    usage = 0.0
    for line in processes.splitlines():
        seconds, cpu, name = line.split(maxsplit=2)
        if name.lower() in RENDERERS:
            return True
        if int(seconds) >= 120:
            rate = float(cpu)
            if rate >= 25:
                return True
            usage += rate
    return usage >= 60 * cpus


def check():
    guest()
    locks = json.loads(
        query("/usr/bin/systemd-inhibit", "--list", "--json=short", "--no-pager")
    )
    if not isinstance(locks, list):
        raise TypeError("Unknown inhibitor state")
    if any(
        "shutdown" in row["what"].split(":") and row["mode"] != "delay" for row in locks
    ):
        return "inhibited"
    if busy(
        query("/usr/bin/ps", "-e", "-o", "etimes=,pcpu=,comm="),
        os.getloadavg()[0],
        os.cpu_count(),
    ):
        return "busy"
    permission = query(
        "/usr/bin/busctl",
        "--system",
        "call",
        "org.freedesktop.login1",
        "/org/freedesktop/login1",
        "org.freedesktop.login1.Manager",
        "CanPowerOff",
    )
    return {'s "yes"': "clear", 's "challenge"': "auth"}.get(permission, "denied")


def confirm(ack):
    """A request only opens a local prompt. Never consume confirmation from mail."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Interactive confirmation required")
    target = guest()
    state = check()
    if state not in READY:
        ack(state)
        return
    phrase = "POWER OFF " + target
    print(f"Shut down the {target} virtual machine?\n")
    print(
        "Save your work. Cancel if a render, build, training run or other long job is active."
    )
    print("Automatic checks can miss work. The host will stay on.")
    if state == "auth":
        print("The system will also require authorization.")
    print(
        f"\nType {phrase} within 45 seconds to continue. Press Enter to cancel.",
        flush=True,
    )
    # Only input received after the prompt is visible may confirm this request.
    fd = sys.stdin.fileno()
    termios.tcflush(fd, termios.TCIFLUSH)
    deadline = time.monotonic() + 45
    ack("confirm")
    remaining = deadline - time.monotonic()
    # Read one terminal record. A partial line (e.g. Ctrl-D) must cancel
    # instead of making readline wait past the deadline for a newline.
    expected = (phrase + "\n").encode("ascii")
    if (
        remaining <= 0
        or not select.select([sys.stdin], [], [], remaining)[0]
        or os.read(fd, len(expected)) != expected
        or time.monotonic() >= deadline
    ):
        print("Cancelled.")
        return
    if guest() != target or check() not in READY:
        print("A new blocker appeared. Shutdown cancelled.")
        return
    # Preserve logind's normal policy, authentication, inhibitors and shutdown hooks.
    if subprocess.run(POWER_OFF, check=False).returncode:
        print("The system declined the request. No forced shutdown was attempted.")
