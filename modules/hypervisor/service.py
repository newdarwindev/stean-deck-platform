"""Render job-owned systemd user units without privileged host changes."""

import os
from pathlib import Path
import shutil
import subprocess


def install(unit, args):
    root = Path.home() / ".config/systemd/user"
    root.mkdir(parents=True, exist_ok=True)
    path = root / (unit + ".service")
    command = [shutil.which(str(args[0])) or str(args[0]), *map(str, args[1:])]

    def quote(s):
        return (
            '"'
            + s.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("%", "%%")
            .replace("$", "$$")
            + '"'
        )

    dependencies = (
        ""
        if unit == "sdp-switch"
        else "Requires=sdp-switch.service\nAfter=sdp-switch.service\n"
    )
    contents = (
        "[Unit]\nDescription=Stean Deck "
        + unit
        + "\n"
        + dependencies
        + "[Service]\nUMask=0077\n"
        + "ExecStart="
        + " ".join(map(quote, command))
        + "\nRestart=always\nRestartSec=3\n"
        + "[Install]\nWantedBy=default.target\n"
    )
    if path.exists() and not path.read_text().startswith(
        "[Unit]\nDescription=Stean Deck "
    ):
        raise ValueError(f"Unit name is already owned: {unit}")
    if not path.exists() or path.read_text() != contents:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(contents)
        os.replace(tmp, path)
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "--user", "enable", "--now", unit], check=True)
