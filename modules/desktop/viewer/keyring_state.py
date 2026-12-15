"""Authorize automatic recovery once per active seat login and keyring incarnation."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import subprocess
import sys

RUNTIME = Path(f"/run/user/{os.getuid()}")
DIRECTORY = RUNTIME / "rdp-login-dashboard"
ENV = {
    **os.environ,
    "XDG_RUNTIME_DIR": str(RUNTIME),
    "DBUS_SESSION_BUS_ADDRESS": f"unix:path={RUNTIME}/bus",
}


def read(*args):
    return subprocess.check_output(
        args, env=ENV, text=True, timeout=3, stderr=subprocess.DEVNULL
    ).strip()


@contextmanager
def serialized():
    DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    with (DIRECTORY / "keyring.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def identity():
    session = read("loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value")
    if not re.fullmatch(r"[a-zA-Z0-9]{1,24}", session):
        return None
    props = dict(
        line.split("=", 1)
        for line in read(
            "loginctl",
            "show-session",
            session,
            "-p",
            "Name",
            "-p",
            "Type",
            "-p",
            "LockedHint",
            "-p",
            "State",
        ).splitlines()
    )
    if props != {"Name": "deck", "Type": "x11", "LockedHint": "no", "State": "active"}:
        return None
    # A new service invocation means the in-memory unlock has been lost.
    invocation = read(
        "systemctl",
        "--user",
        "show",
        "gnome-keyring-daemon.service",
        "-p",
        "InvocationID",
        "--value",
    )
    if not re.fullmatch("[0-9a-f]{32}", invocation) or int(invocation, 16) == 0:
        return None
    return session, invocation


def locked():
    result = read(
        "busctl",
        "--user",
        "get-property",
        "org.freedesktop.secrets",
        "/org/freedesktop/secrets/collection/login",
        "org.freedesktop.Secret.Collection",
        "Locked",
    )
    if result not in ("b true", "b false"):
        raise RuntimeError("Keyring not ready")
    return result == "b true"


def remember(marker, invocation):
    tmp = marker.with_suffix(".new")
    tmp.write_text(invocation + "\n")
    tmp.replace(marker)


def check(request=None, runtime=RUNTIME):
    current = identity()
    if not current:
        return "no-seat"
    session, invocation = current
    marker = runtime / f"stean-unlocked-{session}"
    previous = marker.read_text().strip() if marker.exists() else None
    if previous == invocation:
        return "manual-lock" if locked() else "ready"
    if not locked():
        remember(marker, invocation)
        return "ready"
    if previous == "":
        # Migrate the legacy empty marker conservatively. Only a daemon started
        # *after* that marker is eligible for a new automatic unlock.
        started = read(
            "systemctl",
            "--user",
            "show",
            "gnome-keyring-daemon.service",
            "-p",
            "ActiveEnterTimestamp",
            "--value",
        )
        if (
            not started
            or int(read("date", "-d", started, "+%s")) <= marker.stat().st_mtime
        ):
            remember(marker, invocation)
            return "manual-lock"
    ticket = f"{session}.{invocation}"
    if request is None:
        return "needs " + ticket
    if request != ticket:
        return "changed"
    subprocess.run(
        [
            sys.executable,
            "/opt/stean/packaged/lima-remote-desktop/secret-service.py",
            "unlock",
        ],
        env=ENV,
        check=True,
        timeout=6,
    )
    if identity() != current or locked():
        return "changed"
    remember(marker, invocation)
    return "recovered"


if __name__ == "__main__":
    os.umask(0o077)
    try:
        with serialized():
            print(check(sys.argv[1] if len(sys.argv) == 2 else None))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print("unavailable")
