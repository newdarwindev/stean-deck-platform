"""One viewer-side poller for both persistent panes, independent of VTE and Xfce."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import subprocess
import time

from tones import SURFACE
from focus_frames import CHANGE
from header import BASE, application, footer, heading, phase, window_style

SESSION = "remote-ssh"
WINDOW = SESSION + ":Hosts"
ROLES = ("left", "right")
WRAPPER = Path(__file__).with_name("ssh-pane")
FORMAT = "#{pane_id}\t#{pane_width}\t#{pane_dead}\t#{@remote_retry}\t#{@remote_target}\t#{pane_title}"


def tmux(*args):
    return subprocess.check_output(
        ["tmux", "-u", *args], text=True, timeout=4, stderr=subprocess.DEVNULL
    ).rstrip("\n")


def batch(commands):
    args = []
    for command in commands:
        if args:
            args.append(";")
        args.extend(command)
    if args:
        tmux(*args)


def panes():
    return [
        line.split("\t", 5)
        for line in tmux("list-panes", "-t", WINDOW, "-F", FORMAT).splitlines()
    ]


def setup():
    try:
        tmux("has-session", "-t", "=" + SESSION)
    except subprocess.CalledProcessError:
        tmux(
            "new-session",
            "-d",
            "-s",
            SESSION,
            "-n",
            "Hosts",
            "-x",
            "210",
            "-y",
            "24",
            f"{WRAPPER} left",
        )
    batch(
        [
            ["set", "-t", SESSION, "status", "on"],
            ["set", "-t", SESSION, "status-style", f"bg={BASE},fg=#c4d3df"],
            ["set", "-t", SESSION, "status-interval", "1"],
            ["set", "-t", SESSION, "mouse", "on"],
            ["set", "-s", "escape-time", "20"],
            ["set", "-s", "terminal-features[100]", "xterm-256color:RGB"],
            ["set", "-w", "-t", WINDOW, "remain-on-exit", "on"],
            ["set", "-w", "-t", WINDOW, "automatic-rename", "off"],
            *[
                ["set", "-w", "-t", WINDOW, key, value]
                for key, value in window_style().items()
            ],
            ["set", "-w", "-t", WINDOW, "pane-border-format", " #{@remote_header} "],
            # One event per layout change. No idle process per pane.
            *[
                [
                    "set-hook",
                    "-w",
                    "-t",
                    WINDOW,
                    hook + "[782]",
                    f"run-shell -b 'DISPLAY=:0 /usr/bin/xprop -root -f {CHANGE} 8s -set {CHANGE} changed'",
                ]
                for hook in ("window-pane-changed", "window-layout-changed")
            ],
            ["bind", "-n", "M-Left", "select-pane", "-L"],
            ["bind", "-n", "M-Right", "select-pane", "-R"],
        ]
    )
    rows = panes()
    if len(rows) == 1:
        missing = "left" if rows[0][4] == "right" else "right"
        before = ["-b"] if missing == "left" else []
        tmux("split-window", "-dh", *before, "-t", WINDOW, f"{WRAPPER} {missing}")
        rows = panes()
    # Retain the actual pane IDs across watcher restarts or manual pane moves.
    for role, (pane, _, _, _, target, _) in zip(ROLES, rows):
        if target not in ROLES:
            tmux("set", "-p", "-t", pane, "@remote_target", role)
            target = role
        # Pane styles survive zooming and swapping without selecting a pane.
        tmux("select-pane", "-t", pane, "-P", "bg=" + SURFACE[target])


def fetch(role):
    response = subprocess.check_output(
        [
            "ssh",
            "-qT",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=4",
            "-o",
            "StrictHostKeyChecking=yes",
            "rdp-" + role,
            "python3 /opt/stean/modules/desktop/target/metrics.py",
        ],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=7,
    )
    data = json.loads(response)
    if data["role"] != role:
        raise ValueError("Metric identity mismatch")
    for key in ("totalMiB", "usedMiB", "availableMiB", "freeGiB", "memory", "disk"):
        if not isinstance(data[key], (int, float)) or data[key] < 0:
            raise ValueError("Invalid resource sample")
    age = data.get("sampleAge", 0)
    if not isinstance(age, (float, int)) or not 0 <= age < 18:
        raise ValueError("Invalid sample age")
    return data


@dataclass
class Poll:
    sample: object = None
    future: object = None
    checked: float = 0
    next_check: float = 0
    recovered_until: float = 0
    failed: bool = False
    disconnected: bool = False
    sequence: int = 0
    started: float = 0

    def tick(self, role, now, pool, connected):
        if not connected:
            # The metrics SSH session is independent of the interactive one.
            # Never credit its in-flight or cached sample to a new transport.
            if self.future is not None:
                self.future.cancel()
                self.future = None
            self.sample = None
            self.failed = False
            self.recovered_until = self.next_check = 0
            self.disconnected = True
            return
        if self.future and self.future.done() and now - self.started >= 0.8:
            try:
                self.sample = self.future.result()
                self.checked = now - self.sample.get("sampleAge", 0)
                self.sequence += 1
                if self.failed or self.disconnected:
                    self.recovered_until = now + 10
                self.disconnected = False
                self.failed = False
            except (
                OSError,
                subprocess.SubprocessError,
                ValueError,
                TypeError,
                KeyError,
            ):
                self.failed = True
            self.future = None
            self.next_check = now + (4 if self.failed else 8)
        if not self.future and now >= self.next_check:
            self.started = now
            self.future = pool.submit(fetch, role)

    def age(self, now):
        return None if self.sample is None else now - self.checked


def watch():
    polls = {role: Poll() for role in ROLES}
    setup()
    old = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            rows = panes()
            if len(rows) < 2:
                setup()
                old.clear()
                continue
            now = time.monotonic()
            commands = []
            live = dict.fromkeys(ROLES, False)
            for pane, columns, dead, retry, role, title in rows:
                if role not in ROLES:
                    continue
                if dead == "1":
                    commands.append(["respawn-pane", "-t", pane, f"{WRAPPER} {role}"])
                connected = dead == "0" and retry == "0"
                state = polls[role]
                state.tick(role, now, pool, connected)
                age = state.age(now)
                recovered = now < state.recovered_until
                label, _ = phase(age, connected, state.failed, recovered)
                live[role] = label in {"live", "back"}
                summary = heading(
                    role,
                    int(columns),
                    state.sample,
                    age,
                    int(now * 3),
                    title,
                    connected,
                    state.failed,
                    recovered,
                    bool(state.future),
                )
                options = {
                    "@remote_header": summary,
                    "@remote_hostname": role,
                    "@remote_user_initial": "o",
                    "@remote_app_title": application(title, role),
                    "@remote_state": label,
                    "@remote_samples": str(state.sequence),
                }
                for option, value in options.items():
                    if old.get((pane, option)) != value:
                        commands.append(["set", "-p", "-t", pane, option, value])
                        old[pane, option] = value
            total = sum(int(row[1]) for row in rows) + len(rows) - 1
            status = footer(total, {r: p.sample for r, p in polls.items()}, live)
            if old.get("status") != status:
                commands.append(["set", "-t", SESSION, "status-format[0]", status])
                old["status"] = status
            batch(commands)
            time.sleep(0.35 if any(p.future for p in polls.values()) else 0.9)


if __name__ == "__main__":
    os.umask(0o077)
    with (Path(os.environ["XDG_RUNTIME_DIR"]) / "stean-metrics.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        watch()
