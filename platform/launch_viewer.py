"""Open the accepted workstation in the target graphical session."""

import fcntl
import json
import subprocess
import sys
import time
from pathlib import Path

from fingerprint import fingerprint

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/hypervisor"))
from guest import STATE, PROFILE
from qualify import desktop, receipt as accepted_receipt

PERSISTENT = PROFILE.get("host", {}).get("runtime") == "persistent"
VIEWER_SOCKET = STATE / "viewer/display.sock"
UNIT = "sdp-workspace.service" if PERSISTENT else "stean-workstation-console.service"
GUESTS = ("sdp-switch", "sdp-viewer", "sdp-left", "sdp-right", "sdp-kiosk")


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def unit_property(name):
    return output("systemctl", "--user", "show", UNIT, "-p", name, "--value")


def attached():
    group = unit_property("ControlGroup")
    if not group:
        return False
    sockets = set()
    try:
        pids = (Path("/sys/fs/cgroup") / group.lstrip("/") / "cgroup.procs").read_text()
        for pid in pids.split():
            for fd in (Path("/proc") / pid / "fd").iterdir():
                try:
                    sockets.add(str(fd.readlink()))
                except FileNotFoundError:
                    continue
    except FileNotFoundError:
        return False
    for line in output("ss", "-xH", "state", "established").splitlines():
        fields = line.split()
        if (
            len(fields) == 7
            and fields[3] == str(VIEWER_SOCKET)
            and f"socket:[{fields[6]}]" in sockets
        ):
            return True
    return False


def launch(profile):
    expected = fingerprint(ROOT)
    receipt = accepted_receipt(STATE)
    if receipt["sourceSHA256"] != expected:
        raise ValueError("The synchronized checkout and release receipt must match")
    if (STATE / "installed-profile").read_text().strip() != profile:
        raise ValueError("The installed profile differs from the requested profile")
    environment = output("systemctl", "--user", "show-environment").splitlines()
    if not any(
        line.startswith(("DISPLAY=", "WAYLAND_DISPLAY=")) and line.split("=", 1)[1]
        for line in environment
    ):
        raise ValueError(
            "Sign into the target desktop as the SSH user before launching"
        )
    subprocess.run(
        ["systemctl", "--user", "start", *GUESTS, "sdp-unlock.timer"], check=True
    )
    wait_for(VIEWER_SOCKET.is_socket, "The viewer VM did not open its display socket")
    if VIEWER_SOCKET.stat().st_mode & 0o077:
        raise ValueError("The viewer display must be an owner-only Unix socket")
    if PERSISTENT:
        desktop()
        subprocess.run(["systemctl", "--user", "start", UNIT], check=True)
    elif unit_property("ActiveState") not in ("active", "activating"):
        subprocess.run(
            [
                "systemd-run",
                "--user",
                "--collect",
                f"--unit={UNIT}",
                "--property=Type=exec",
                "--property=ExitType=cgroup",
                f"--setenv=SDP_STATE={STATE}",
                "/usr/bin/python3",
                str(ROOT / "modules/desktop/console.py"),
            ],
            check=True,
        )
    wait_for(attached, f"The viewer did not connect. Check journalctl --user -u {UNIT}")
    if PERSISTENT:
        lines = [
            line
            for line in output("wmctrl", "-l").splitlines()
            if line.endswith("Stean Deck · Workstation")
        ]
        if len(lines) != 1 or int(lines[0].split()[1]) != PROFILE["host"]["workspace"]:
            raise RuntimeError(
                "Expected exactly one viewer on its configured workspace"
            )
    print(f"Stean Deck Workstation connected to {VIEWER_SOCKET}")
    print(f"Acceptance {receipt['testedAt']} · {expected}")


def wait_for(probe, error):
    grace = PROFILE.get("host", {}).get("bootGraceSeconds", 0)
    uptime = float(Path("/proc/uptime").read_text().split()[0])
    deadline = time.monotonic() + 45 + max(0, grace - uptime)
    while time.monotonic() < deadline:
        if probe():
            return
        time.sleep(1)
    raise RuntimeError(error)


if __name__ == "__main__":
    try:
        with (STATE / "viewer-launch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            launch(*sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
