"""Attach an additional terminal to the persistent viewer session."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE

os.execvp(
    "ssh",
    [
        "ssh",
        "-t",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UserKnownHostsFile=" + str(STATE / "known_hosts"),
        "-i",
        str(STATE / "access"),
        "-p",
        str(PROFILE["roles"]["viewer"]["ssh"]),
        "deck@127.0.0.1",
        "tmux attach -t '=remote-ssh'",
    ],
)
