"""Release the host-owned credential only to a newly authorized graphical login."""

from pathlib import Path
import os
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE, ssh

COMMAND = "python3 /opt/stean/modules/desktop/viewer/keyring_state.py"


def recover(secret, port, transport=ssh):
    if (
        not secret.is_file()
        or secret.is_symlink()
        or not secret.stat().st_size
        or secret.stat().st_uid != os.getuid()
        or secret.stat().st_mode & 0o077
    ):
        return "private credential unavailable"
    response = (
        transport(port, COMMAND, input=b"", stdout=subprocess.PIPE, timeout=8)
        .stdout.decode()
        .strip()
    )
    ticket = re.fullmatch(r"needs ([a-zA-Z0-9]{1,24}\.[a-f0-9]{32})", response)
    if not ticket:
        return (
            response
            if response in {"no-seat", "ready", "manual-lock"}
            else "unavailable"
        )
    result = transport(
        port,
        COMMAND + " " + ticket[1],
        input=secret.read_bytes(),
        stdout=subprocess.PIPE,
        timeout=10,
    ).stdout
    return "recovered" if result.strip() == b"recovered" else "retry"


def unlock():
    try:
        status = recover(STATE / "keyring-master", PROFILE["roles"]["viewer"]["ssh"])
    except (OSError, subprocess.SubprocessError):
        # A powered-down / still booting viewer is normal during maintenance.
        return
    if status == "recovered":
        print("Viewer login collection recovered")
    elif status == "private credential unavailable":
        sys.exit(status)


if __name__ == "__main__":
    unlock()
