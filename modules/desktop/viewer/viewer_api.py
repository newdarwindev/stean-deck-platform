#!/usr/bin/env python3
"""Opt-in commands for the current Viewer. Consumed by the existing GTK loop."""

import fcntl
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import uuid

from viewer_tiles import frame, query, targets

SELF = Path(__file__).resolve()
COMMANDS = json.loads(
    (SELF.parents[2] / "telemetry/fixtures/viewer/index.json").read_text()
)
LINK = Path.home() / ".local/bin/stean-viewer"
RUNTIME = Path(f"/run/user/{os.getuid()}/stean-viewer")
WINDOW = "remote-ssh:Hosts"
PANE_FORMAT = (
    "#{pane_id} #{@remote_target} #{pane_active} #{window_zoomed_flag} #{pane_width}"
)
UNITS = ("desktop", "tunnel", "rdp@left", "rdp@right", "tmux", "workbench", "terminal")


def enabled():
    return LINK.is_symlink() and LINK.readlink() == SELF


def install():
    LINK.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not enabled():
        LINK.symlink_to(SELF)  # refuses unrelated files, including dangling links
    return "Viewer commands enabled. Try ~/.local/bin/stean-viewer status"


def uninstall():
    if enabled():
        LINK.unlink()
    return "Viewer commands disabled. The dashboard will restore the standard split."


def directory():
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    info = RUNTIME.lstat()
    if (
        RUNTIME.is_symlink()
        or not RUNTIME.is_dir()
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Expected a private runtime directory")
    return RUNTIME


def publish(path, value):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(value, tmp)
    os.replace(tmp.name, path)


def call(name):
    if not enabled():
        raise ValueError("First run the install command on the Ubuntu Viewer")
    if name not in COMMANDS or name in ("install", "uninstall"):
        raise ValueError("Unknown layout command")
    folder = directory()
    deadline = time.monotonic() + 7
    with (folder / "client.lock").open("a") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError("Another Viewer command is pending")
                time.sleep(0.05)
        ticket = uuid.uuid4().hex
        request = folder / "request"
        response = folder / "response"
        deadline = time.monotonic() + 7
        publish(request, [ticket, deadline, name])
        try:
            while time.monotonic() < deadline:
                time.sleep(0.04)
                if response.is_file():
                    ack, success, result = json.loads(response.read_text())
                    if ack == ticket:
                        response.unlink(missing_ok=True)
                        if not success:
                            raise ValueError(result)
                        return result
            raise TimeoutError("No reply. Check the Viewer login and dashboard.")
        finally:
            request.unlink(missing_ok=True)


def panes():
    lines = query("tmux", "list-panes", "-t", WINDOW, "-F", PANE_FORMAT).splitlines()
    found = {}
    for line in lines:
        pid, host, active, zoom, width = line.split()
        if not re.fullmatch(r"%\d+", pid) or host not in ("left", "right"):
            raise ValueError("Unknown SSH pane")
        found[host] = (pid, active == "1", zoom == "1", int(width))
    if len(lines) != 2 or len(found) != 2 or sum(row[1] for row in found.values()) != 1:
        raise ValueError("Waiting for the two Workbench panes")
    return found


def select(name):
    items = panes()
    current = next(role for role, row in items.items() if row[1])
    active, _, zoom, _ = items[current]
    role = current
    if name == "next-pane":
        role = "right" if current == "left" else "left"
    elif name.startswith(("pane-", "zoom-")):
        role = name.split("-")[-1]
    target = items[role][0]
    if name == "toggle-zoom":
        query("tmux", "resize-pane", "-Z", "-t", active)
    elif name in ("unzoom", "even-panes"):
        if zoom:
            query("tmux", "resize-pane", "-Z", "-t", active)
        if name == "even-panes":
            query("tmux", "select-layout", "-t", WINDOW, "even-horizontal")
    else:
        if active != target:
            query("tmux", "select-pane", "-Z", "-t", target)
        if name.startswith("zoom-") and not zoom:
            query("tmux", "resize-pane", "-Z", "-t", target)
    return role


class Layout:
    def __init__(self):
        self.active = False
        self.reset()

    def reset(self):
        self.upper, self.left, self.reversed = 72, 50, False

    @property
    def standard(self):
        return (self.upper, self.left, self.reversed) == (72, 50, False)

    def rectangles(self, w, h):
        return targets(w, h, upper=self.upper, left=self.left, swap=self.reversed)

    def summary(self, w, h):
        rect = self.rectangles(w, h)
        side = "right" if self.reversed else "left"
        return f"Left RDP on the {side} · {rect['Left RDP'][2]} px wide · {rect['Right RDP'][2]} px for Right RDP · {rect['SSH Workbench'][3]} px for the Workbench"

    def execute(self, name, rows, width, height):
        if name not in COMMANDS or name in {"install", "uninstall"}:
            raise ValueError("Unknown action")
        if name == "help":
            return "\n".join(
                f"{key:16} {entry['title']}" for key, entry in COMMANDS.items()
            )
        if name == "status":
            return (
                self.summary(width, height)
                + "\nMapped windows · "
                + ", ".join(sorted(rows))
            )
        if name == "display":
            return f"Display {width}×{height}\n" + next(
                (line for line in query("wmctrl", "-d").splitlines() if "*" in line),
                "No work area",
            )
        if name == "geometry":
            return (
                "\n".join(
                    f"{title:16} {frame(row[0])}" for title, row in sorted(rows.items())
                )
                or "No mapped windows"
            )
        if name == "services":
            output = subprocess.run(
                [
                    "systemctl",
                    "--user",
                    "is-active",
                    *("stean-" + s + ".service" for s in UNITS),
                ],
                text=True,
                timeout=3,
                capture_output=True,
            ).stdout.splitlines()
            return "\n".join(
                f"{unit:14} {state}" for unit, state in zip(UNITS, output, strict=True)
            )
        if name == "panes":
            return "\n".join(
                f"{role:6} {pid} · {columns} columns"
                + (" · active" if active else "")
                + (" · zoomed" if active and zoom else "")
                for role, (pid, active, zoom, columns) in panes().items()
            )
        focus = {
            "desktop-left": "Left RDP",
            "desktop-right": "Right RDP",
            "terminal": "SSH Workbench",
        }
        pane = name in (
            "pane-left",
            "pane-right",
            "next-pane",
            "zoom-left",
            "zoom-right",
            "toggle-zoom",
            "unzoom",
            "even-panes",
        )
        if name in focus or pane:
            title = focus.get(name, "SSH Workbench")
            if title not in rows:
                raise ValueError("Waiting for " + title)
            label = title
            if pane:
                label += " · " + select(name)
            query("wmctrl", "-ia", rows[title][0])
            return label
        if name == "reset":
            self.reset()
        elif name in ("balanced", "left-wide", "right-wide"):
            self.left = {"balanced": 50, "left-wide": 60, "right-wide": 40}[name]
        elif name in ("grow-left", "grow-right"):
            self.left = max(35, min(65, self.left + (5 if name == "grow-left" else -5)))
        elif name in ("swap", "unswap"):
            self.reversed = name == "swap" and not self.reversed
        elif name in ("normal-height", "shell-room", "screen-room"):
            self.upper = {"normal-height": 72, "shell-room": 60, "screen-room": 80}[
                name
            ]
        elif name in ("bigger-shell", "smaller-shell"):
            self.upper = max(
                60, min(80, self.upper + (4 if name == "smaller-shell" else -4))
            )
        else:
            raise ValueError("Unknown layout command")
        return "Requested · " + self.summary(width, height)

    def poll(self, rows, width, height):
        """Read at most one local command. Stale commands never survive a pause."""
        if not enabled():
            if self.active:
                self.reset()
                self.active = False
                return True
            return False
        self.active = True
        request = RUNTIME / "request"
        if not request.exists():
            return False
        folder = directory()
        if (
            request.is_symlink()
            or not request.is_file()
            or request.stat().st_size > 256
        ):
            return False
        try:
            ticket, expiry, action = json.loads(request.read_text())
            if not isinstance(ticket, str) or not re.fullmatch("[0-9a-f]{32}", ticket):
                return False
            if (
                not isinstance(expiry, (int, float))
                or not 0 < expiry - time.monotonic() <= 8
            ):
                return False
            if not isinstance(action, str):
                return False
        finally:
            request.unlink(missing_ok=True)
        try:
            response = [ticket, True, self.execute(action, rows, width, height)]
        except (ValueError, OSError, subprocess.SubprocessError):
            response = [
                ticket,
                False,
                "Command unavailable. Check the Viewer windows and Workbench.",
            ]
        publish(folder / "response", response)
        return True


def main():
    os.umask(0o077)
    if (
        socket.gethostname().split(".")[0] != "viewer"
        or not Path("/opt/stean/.persistent-workstation").is_file()
        or os.getuid() == 0
    ):
        sys.exit("Run in a local Ubuntu Viewer terminal as the dashboard user")
    name = sys.argv[1] if len(sys.argv) == 2 else "help"
    if len(sys.argv) > 2 or name not in COMMANDS:
        sys.exit("Choose a Viewer command. Use help to list commands.")
    try:
        if name == "install":
            print(install())
        elif name == "uninstall":
            print(uninstall())
        else:
            print(call(name))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
