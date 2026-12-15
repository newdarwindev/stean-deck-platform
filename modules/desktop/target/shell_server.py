"""Start a foreground shell server or wait for a pre-upgrade one to exit."""

import os
from pathlib import Path
import select
import subprocess

COMMAND = ["/usr/bin/tmux", "-u", "-L", "stean-shell"]


def existing_pid(command):
    result = subprocess.run(
        [*command, "-N", "display-message", "-p", "#{pid}"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode == 0:
        return int(result.stdout)


def run(command=COMMAND):
    # A previous SSH login could win the race with the user's default.target
    # and own this socket. Keep that session intact while systemd monitors it.
    while (pid := existing_pid(command)) is not None:
        try:
            fd = os.pidfd_open(pid)
        except ProcessLookupError:
            continue
        try:
            if existing_pid(command) != pid:
                continue
            watcher = select.poll()
            watcher.register(fd, select.POLLIN)
            watcher.poll()
        finally:
            os.close(fd)
    os.execv(
        command[0], [*command, "-f", str(Path(__file__).with_name("shell.conf")), "-D"]
    )


if __name__ == "__main__":
    run()
