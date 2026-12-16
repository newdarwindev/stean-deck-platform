"""Keep a managed monitoring desktop available after the viewer disconnects."""

import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import tempfile


def policy(text):
    # Modify only the known old Stean settings. The default UB policy rejoins
    # the same user at the same colour depth, even after a display resize.
    sections = re.split(r"(?m)^(\[[^\]\n]+\]$)", text)
    if sections.count("[Sessions]") != 1:
        raise ValueError("Unexpected sesman session section")
    i = sections.index("[Sessions]") + 1
    settings = sections[i]
    for key, expected, allowed in (
        ("Policy", "Default", {"default", "ub"}),
        ("IdleTimeLimit", "0", {"0"}),
        ("DisconnectedTimeLimit", "0", {"60", "0"}),
        ("KillDisconnected", "false", {"true", "false"}),
    ):
        field = rf"(?im)^{key}=([^\n]+)$"
        values = re.findall(field, settings)
        if len(values) != 1 or values[0].strip().lower() not in allowed:
            raise ValueError(f"Preserving nonstandard xrdp setting for {key}")
        if key in ("KillDisconnected", "DisconnectedTimeLimit"):
            settings = re.sub(field, f"{key}={expected}", settings)
    sections[i] = settings
    return "".join(sections)


def apply(path, backup, owner=(0, 0)):
    mode = path.lstat()
    if not stat.S_ISREG(mode.st_mode) or (mode.st_uid, mode.st_gid) != owner:
        raise ValueError("Unexpected xrdp configuration")
    before = path.read_text()
    after = policy(before)
    if before == after:
        return
    service = ["systemctl", "reload", "xrdp-sesman"]
    if (
        subprocess.check_output(
            ["systemctl", "show", "xrdp-sesman", "-p", "CanReload", "--value"],
            text=True,
        ).strip()
        != "yes"
    ):
        raise ValueError("The active service cannot reload safely")
    if not backup.exists():
        with backup.open("x") as stream:
            stream.write(before)

    def publish(data):
        with tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, delete=False
        ) as out:
            out.write(data)
            os.fchmod(out.fileno(), stat.S_IMODE(mode.st_mode))
        os.replace(out.name, path)

    publish(after)
    try:
        subprocess.run(service, check=True, timeout=15)
        subprocess.run(["systemctl", "is-active", "--quiet", "xrdp-sesman"], check=True)
    except (OSError, subprocess.SubprocessError):
        publish(before)
        subprocess.run(service, check=False, timeout=15)
        raise


if __name__ == "__main__":
    os.umask(0o077)
    if (
        os.getuid() != 0
        or socket.gethostname().split(".")[0] not in {"left", "right"}
        or not Path("/opt/stean/.persistent-workstation").is_file()
    ):
        raise SystemExit("Expected a managed Kali seat")
    apply(Path("/etc/xrdp/sesman.ini"), Path("/var/backups/stean-sesman.ini"))
