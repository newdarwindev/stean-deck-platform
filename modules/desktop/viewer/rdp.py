"""One pinned FreeRDP client. The user manager owns retries and process lifetime."""

import os
from pathlib import Path
import re
import subprocess
import sys
import time

from keyring_state import DIRECTORY, locked, serialized

CONFIG = Path.home() / ".config/lima-remote-desktop/targets.env"
LIMIT = 512 * 1024
PIN = re.compile(r"(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2}")


def client(role, settings, width, height):
    if role not in ("left", "right"):
        raise ValueError("Invalid dashboard target")
    pin = settings[role.upper() + "_CERT_SHA256"]
    account = settings[role.upper() + "_RDP_USER"]
    hostname = settings["RIGHT_RDP_HOST"]
    if (
        not PIN.fullmatch(pin)
        or not re.fullmatch(r"[\w.-]+", hostname)
        or not re.fullmatch(r"[\w.-]+", account)
    ):
        raise ValueError("Invalid dashboard pairing")
    endpoint = "127.0.0.1:13389" if role == "left" else hostname + ":3389"
    half = width // 2
    inner_w = (half if role == "left" else width - half) - 4
    inner_h = height * 72 // 100 - 4
    return [
        "xfreerdp",
        "/v:" + endpoint,
        "/u:" + account,
        "/from-stdin:force",
        "/cert:fingerprint:sha256:" + pin,
        "/t:" + role.title() + " RDP",
        "/wm-class:dashboard-rdp-" + role,
        f"/size:{inner_w}x{inner_h}",
        "/dynamic-resolution",
        "-clipboard",
        "/log-level:WARN",
    ]


def append(path, data, limit=LIMIT):
    """Keep at most one previous segment and one active private segment."""
    if not data:
        return
    if path.exists() and path.stat().st_size + len(data) > limit:
        path.replace(path.with_suffix(".previous"))
    with path.open("ab") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(data[-limit:])


def password(role):
    with serialized():
        if locked():
            return None
        value = subprocess.check_output(
            [
                "secret-tool",
                "lookup",
                "application",
                "rdp-dashboard",
                "host",
                "rdp-" + role,
            ],
            stderr=subprocess.DEVNULL,
            timeout=5,
        ).rstrip(b"\r\n")
        return value or None


def run(role):
    os.umask(0o077)
    DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    settings = dict(
        line.split("=", 1) for line in CONFIG.read_text().splitlines() if "=" in line
    )
    geometry = subprocess.check_output(
        ["xdotool", "getdisplaygeometry"], timeout=4
    ).split()
    command = client(role, settings, *map(int, geometry))
    state = DIRECTORY / (role + ".state")
    log = DIRECTORY / (role + ".log")
    state.write_text("Waiting for login keyring")
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        try:
            secret = password(role)
            if secret:
                break
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass
        time.sleep(2)
    else:
        return 75
    state.write_text("Connecting over the private network")
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as proc:
        try:
            proc.stdin.write(secret + b"\n")
            proc.stdin.close()
        finally:
            del secret
        while True:
            chunk = os.read(proc.stdout.fileno(), 8192)
            if not chunk:
                break
            append(log, chunk)
        state.write_text("Connection lost  ·  retrying")
        return proc.wait()


if __name__ == "__main__":
    sys.exit(run(sys.argv[1]))
