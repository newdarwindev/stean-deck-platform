"""Opt-in client recovery tests on an accepted, unattended Strix Viewer.

Never type into a shell, terminate a VM, touch a host login or change a password.
"""

from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import pty
import signal
import struct
import subprocess
import sys
import termios
import time

ROOT = Path(__file__).resolve().parents[1]
CHECK = Path(__file__).with_name("recovery_viewer.py")
ACTIONS = (
    "standalone",
    "ssh-left",
    "ssh-right",
    "terminal",
    "workbench",
    "desktop",
    "rdp-left",
    "rdp-right",
    "tunnel",
    "keyring",
    "relogin",
)


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def shell_ids(guest):
    # Record IDs only. A recorded pane PID survives both SSH and Xfce reconnects.
    command = """pgrep -u operator -x Xorg
sudo -Hu operator tmux -N -L stean-shell list-panes -t =terminal -F '#{session_id} #{window_id} #{pane_id} #{pane_pid}'"""
    ids = {}
    for role in ("left", "right"):
        result = guest(role, command, timeout=8).splitlines()
        require(len(result) == 2 and result[0].isdigit(), "Expected one Xorg and shell")
        ids[role] = result
    return ids


def clients(guest):
    rows = guest(
        "viewer",
        "tmux -N list-clients -t =remote-ssh -F '#{client_pid} #{client_width} #{client_height} #{window_width}'",
        timeout=6,
    )
    return {
        int(pid): (int(w), int(h), int(actual))
        for pid, w, h, actual in (row.split() for row in rows.splitlines())
    }


def resize(fd, width, height):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))


def standalone(guest):
    original = clients(guest)
    require(len(original) == 1, "Leave existing standalone clients alone")
    main = next(iter(original))
    columns, height, _ = original[main]
    widths = (min(110, columns - 10), columns + 20)
    require(widths[0] >= 72, "The Viewer is too narrow for a resize test")
    with ExitStack() as stack:
        master, slave = pty.openpty()
        stack.callback(os.close, master)
        stack.callback(os.close, slave)
        os.set_blocking(master, False)
        resize(slave, widths[0], height)
        process = subprocess.Popen(
            [sys.executable, ROOT / "modules/desktop/workbench.py"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        try:
            for idx, width in enumerate(widths):
                if idx:
                    resize(slave, width, height)
                    process.send_signal(signal.SIGWINCH)
                deadline = time.monotonic() + 16
                while time.monotonic() < deadline:
                    require(process.poll() is None, "Standalone SSH client exited")
                    try:
                        # Discard terminal output. Never echo it to the test log.
                        os.read(master, 65536)
                    except BlockingIOError:
                        pass
                    rows = clients(guest)
                    require(main in rows and len(rows) <= 2, "Unexpected tmux clients")
                    other = set(rows) - {main}
                    if other:
                        w, h, actual = rows[other.pop()]
                        if (w, h, actual) == (width, height, min(width, columns)):
                            break
                    time.sleep(0.2)
                else:
                    raise RuntimeError("Concurrent tmux resizing failed")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        for _ in range(25):
            if clients(guest) == original:
                return dict(
                    widths=widths, originalColumns=columns, clientsRestored=True
                )
            time.sleep(0.2)
        raise RuntimeError("Original Viewer client did not regain its layout")


def timer_start():
    return int(
        subprocess.check_output(
            [
                "systemctl",
                "--user",
                "show",
                "-p",
                "ExecMainStartTimestampMonotonic",
                "--value",
                "sdp-unlock.service",
            ],
            text=True,
        )
    )


def unattended(workspace):
    current = int(subprocess.check_output(["xdotool", "get_desktop"], text=True))
    require(
        current != workspace,
        "Switch away from the workstation before the recovery test",
    )


def verify(actions):
    from acceptance import guest, PROFILE, STATE
    from fingerprint import fingerprint
    from launch_viewer import attached
    from qualify import desktop, receipt

    host = PROFILE.get("host", {})
    require(
        host.get("runtime") == "persistent" and host.get("os") == "kali", "Strix only"
    )
    require(all(a in ACTIONS for a in actions), "Unknown recovery exercise")
    desktop()
    with ExitStack() as stack:
        for lock in (
            STATE / "deploy.lock",
            STATE / "viewer-launch.lock",
            Path(os.environ["XDG_RUNTIME_DIR"]) / "stean-display-test.lock",
        ):
            stream = stack.enter_context(lock.open("a"))
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(
            receipt(STATE)["sourceSHA256"] == fingerprint(ROOT) and attached(),
            "Launch the accepted source first",
        )
        previous = shell_ids(guest)
        for action in actions:
            unattended(host["workspace"])
            start = timer_start()
            if action == "standalone":
                guest("viewer", "python3 -B - status", CHECK.read_bytes(), timeout=20)
                report = standalone(guest)
            else:
                report = json.loads(
                    guest(
                        "viewer",
                        "python3 -B - " + action,
                        CHECK.read_bytes(),
                        timeout=155,
                    )
                )
            if action == "keyring":
                require(timer_start() > start, "Host recovery timer did not run")
            require(shell_ids(guest) == previous, "Xorg or remote shell was replaced")
            require(attached(), "The workstation disconnected")
            print(
                action, json.dumps(report), "both guest sessions retained", flush=True
            )


if __name__ == "__main__":
    os.umask(0o077)
    verify(sys.argv[1:] or ACTIONS)
