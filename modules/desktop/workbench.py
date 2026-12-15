"""Attach an additional terminal to the persistent viewer session."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE


def main():
    environment = os.environ.copy()
    # The deliberately small viewer image includes xterm-256color but not
    # Kitty's optional xterm-kitty terminfo entry. SSH forwards TERM in the
    # allocated PTY, so advertise the terminal definition available on both
    # sides instead of letting tmux reject the attachment.
    environment["TERM"] = "xterm-256color"
    os.execvpe(
        "ssh",
        [
            "ssh",
            "-t",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=8",
            "-o",
            "ServerAliveInterval=10",
            "-o",
            "ServerAliveCountMax=2",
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
        environment,
    )


if __name__ == "__main__":
    main()
