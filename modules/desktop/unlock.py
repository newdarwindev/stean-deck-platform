"""Unlock the viewer's login collection once per X11 session from host-owned state."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE, ssh


def unlock():
    secret = STATE / "keyring-master"
    if not secret.is_file():
        return
    port = PROFILE["roles"]["viewer"]["ssh"]
    command = """set -eu
session=$(loginctl show-seat seat0 -p ActiveSession --value)
test -n "$session" && test "$(loginctl show-session "$session" -p Name --value)" = deck || exit 0
marker=/run/user/$(id -u)/stean-unlocked-$session
test -e "$marker" && exit 0
python3 /opt/stean/modules/desktop/viewer/secret-service.py unlock
install -m 600 /dev/null "$marker"
"""
    ssh(port, command, input=secret.read_bytes())


if __name__ == "__main__":
    unlock()
