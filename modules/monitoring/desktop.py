"""Own the monitoring applications for exactly one active target X11 session."""

import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

from layout import workarea

BASE = Path(__file__).resolve().parent
ROLE = socket.gethostname().split(".")[0]
RETRY = 4


def terminal(name, command):
    width = workarea()[2]
    size = "8.5" if width < 760 else "9.5" if width < 1110 else "10.5"
    return [
        "xfce4-terminal",
        "--disable-server",
        "--title=" + name,
        "--dynamic-title-mode=none",
        "--hide-menubar",
        "--hide-toolbar",
        "--hide-scrollbar",
        "--color-bg=#0b1522",
        "--color-text=#dce9f7",
        "--font=JetBrainsMono Nerd Font Mono " + size,
        "--execute",
        "/bin/bash",
        str(BASE / command),
    ]


def apps(role):
    if role == "kiosk":
        return {"Kiosk": lambda: ["python3", str(BASE / "kiosk/display.py")]}
    programs = {
        "Layout": lambda: ["python3", str(BASE / "layout.py")],
        "Codex Agents": lambda: terminal("Codex Agents", "agents-terminal.sh"),
        "Recover agents": lambda: [
            "bash",
            str(BASE / "pane-recovery.sh"),
            "codex-agents",
        ],
    }
    if role == "left":
        for title, file in (
            ("Langfuse Monitor", "observations.py"),
            ("Deck controls", "controls.py"),
            ("Report", "report.py"),
            ("Dashboards", "browsers.py"),
        ):
            programs[title] = lambda f=file: ["python3", str(BASE / "left" / f)]
        panels = ["Console resources"]
    elif role == "right":
        programs["STRIX OBSERVE"] = lambda: terminal(
            "STRIX OBSERVE", "right/observe.sh"
        )
        programs["Recover observe"] = lambda: [
            "bash",
            str(BASE / "pane-recovery.sh"),
            "observe",
        ]
        panels = ["Resources", "Repositories and Actions", "Engineering KPIs"]
    else:
        raise ValueError("Unknown monitoring desktop")
    for title in panels:
        programs[title] = lambda t=title: ["python3", str(BASE / "right/panel.py"), t]
    return programs


def main():
    os.umask(0o077)
    programs = apps(ROLE)
    children = {}
    due = {}
    if ROLE == "left":
        subprocess.run(
            ["bash", str(BASE.parent / "desktop/start-kiosk.sh")], check=True
        )
    while True:
        if subprocess.run(
            ["xset", "q"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
        ).returncode:
            return
        now = time.monotonic()
        for name, command in programs.items():
            child = children.get(name)
            if child and child.poll() is not None:
                print(f"Restoring {name} after exit {child.returncode}", flush=True)
                del children[name]
                due[name] = now + RETRY
            if name not in children and due.get(name, 0) <= now:
                children[name] = subprocess.Popen(command())
        time.sleep(2)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    main()
