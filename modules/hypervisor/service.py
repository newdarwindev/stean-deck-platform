"""Render job-owned systemd user units without privileged host changes."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import installation  # noqa: F401 - validate and apply the registered state path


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
        else "Wants=sdp-switch.service\nAfter=sdp-switch.service\n"
    )
    admission = stop = ""
    if unit in {"sdp-viewer", "sdp-left", "sdp-right", "sdp-kiosk"}:
        state = Path(
            os.environ.get(
                "SDP_STATE", Path.home() / ".local/state/stean-deck-platform"
            )
        )
        from guest import PROFILE, PROFILE_PATH, ROOT

        if PROFILE.get("host", {}).get("runtime") == "persistent":
            admission = (
                "Environment="
                + quote("SDP_PROFILE=" + PROFILE_PATH)
                + "\n"
                + "ExecStartPre="
                + quote(sys.executable)
                + " "
                + quote(str(ROOT / "platform/qualify.py"))
                + " --start-guest "
                + unit[4:]
                + "\n"
            )
        stop_command = [
            sys.executable,
            Path(__file__).with_name("shutdown.py"),
            state / unit[4:] / "qmp.sock",
        ]
        stop = "ExecStop=" + " ".join(quote(str(arg)) for arg in stop_command)
        stop += "\nTimeoutStopSec=180\n"
    contents = (
        "[Unit]\nDescription=Stean Deck "
        + unit
        + "\n"
        + dependencies
        + "StartLimitIntervalSec=0\n[Service]\nUMask=0077\n"
        + ("CPUWeight=40\nIOWeight=40\n" if stop else "")
        + "ExecStartPre="
        + quote(sys.executable)
        + " "
        + quote(str(Path(__file__).with_name("installation.py")))
        + "\n"
        + ("ExecStartPre=/usr/bin/test -w /dev/kvm\n" if stop and not admission else "")
        + admission
        + "ExecStart="
        + " ".join(map(quote, command))
        + "\n"
        + stop
        + "Restart=always\nRestartSec=10\n"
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
