"""Operate only the enrolled guest's own named workspaces and terminal views."""

import getpass
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

PRIMARY = {"left": "Langfuse Monitor", "right": "STRIX OBSERVE"}
AGENTS = "Codex Agents"
COMMON = {
    "status": "Show the current desktop and resolution",
    "home": "Return to the main monitor",
    "next": "Next workspace",
    "prev": "Previous workspace",
    "agents": "Open the Codex command center",
    "activity": "Show agent activity",
    "focus": "Focus the main monitor",
    "wide": "Fullscreen the main monitor",
    "agent-full": "Fullscreen the agent terminal",
    "tile": "Restore the split monitor view",
    "resources": "Show system resources",
}
BROWSER = {
    "desk": ("home", "Dashboard hub and health report"),
    "portal": ("portal", "Local dashboard links"),
    "native": ("native", "Both Langfuse windows"),
    "traces": ("traces", "Langfuse diagnostics"),
    "sessions": ("sessions", "Langfuse conversations"),
    "board": ("board", "Homarr board"),
    "usage": ("activity", "Usage overview"),
    "report": ("report", "Cluster report"),
}
LEFT = {
    "kiosk": "Nested Ubuntu clock",
    "controls": "Focus Deck controls",
    **{key: text for key, (_, text) in BROWSER.items()},
}
OBSERVE = {
    "overview": "Overview",
    "k9s": "K9s",
    "docker": "Docker",
    "host": "Host",
    "storage": "Storage",
    "logs": "Logs",
    "podman": "Overview",
}
RIGHT = {
    "repos": "Repositories and Actions",
    "kpi": "Engineering KPIs",
    "overview": "STRIX OBSERVE overview",
    "k9s": "Read-only K9s",
    "docker": "Lazydocker",
    "host": "btop",
    "storage": "Filesystem and I/O panels",
    "logs": "System and user journals",
    "podman": "Focus the rootless Podman pane",
}
ACTIONS = {
    **COMMON,
    **{k: "LEFT · " + v for k, v in LEFT.items()},
    **{k: "RIGHT · " + v for k, v in RIGHT.items()},
}


def enabled(name, role):
    return role in PRIMARY and (
        name in COMMON or name in (LEFT if role == "left" else RIGHT)
    )


def wait_for(predicate, seconds=3):
    end = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() >= end:
            raise TimeoutError("View did not acknowledge the command")
        time.sleep(0.08)


def local_display():
    if (
        getpass.getuser() != "operator"
        or not Path("/opt/stean/.persistent-workstation").is_file()
    ):
        raise ValueError("Not a managed desktop")
    runtime = Path(f"/run/user/{os.getuid()}")
    session = runtime / "stean-ui.env"
    if session.is_symlink() or session.stat().st_uid != os.getuid():
        raise ValueError("Wrong graphical user")
    env = dict(line.split("=", 1) for line in session.read_text().splitlines())
    if (
        not re.fullmatch(r":[0-9]+(?:\.[0-9]+)?", env["DISPLAY"])
        or Path(env["XAUTHORITY"]) != Path.home() / ".Xauthority"
    ):
        raise ValueError("Not a local display")
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(Path.home()),
        "DISPLAY": env["DISPLAY"],
        "XAUTHORITY": env["XAUTHORITY"],
        "XDG_RUNTIME_DIR": str(runtime),
        "LC_ALL": "C.UTF-8",
    }


class Desktop:
    def __init__(self, role, env):
        self.role = role
        self.primary = PRIMARY[role]
        self.env = env

    def run(self, *argv):
        return subprocess.check_output(
            argv, env=self.env, text=True, timeout=3, stderr=subprocess.DEVNULL
        ).strip()

    def workspace(self):
        data = self.run("wmctrl", "-d").splitlines()
        if len(data) != 4:
            raise ValueError("Unexpected workspace layout")
        active = next(row for row in data if row.split()[1] == "*")
        index = int(active.split()[0])
        size = re.search(r"DG:\s+(\d+x\d+)", active)[1]
        return index, size

    def switch(self, index):
        self.run("wmctrl", "-s", str(index))
        wait_for(lambda: self.workspace()[0] == index)

    def window(self, title):
        entries = [
            line.split(None, 3) for line in self.run("wmctrl", "-l").splitlines()
        ]
        (wid,) = [row[0] for row in entries if len(row) == 4 and row[3] == title]
        return wid

    def focus(self, title):
        wid = self.window(title)
        self.run("wmctrl", "-ia", wid)

        def active():
            # Xfwm can append a zero word to the 32-bit window ID on LP64.
            value = self.run("xprop", "-root", "_NET_ACTIVE_WINDOW")
            match = re.search(r"#\s*(0x[0-9a-fA-F]+)\b", value)
            return match and int(match[1], 16) == int(wid, 16)

        wait_for(active)

    def fullscreen(self, title, on):
        wid = self.window(title)

        def matches():
            return (
                "_NET_WM_STATE_FULLSCREEN"
                in self.run("xprop", "-id", wid, "_NET_WM_STATE")
            ) == on

        if not matches():
            self.run(
                "wmctrl", "-ir", wid, "-b", ("add" if on else "remove") + ",fullscreen"
            )
            wait_for(matches)

    def tab(self, session, name, pane=None):
        tmux = ["tmux", "-N", "-L", "default"]
        target = session + ":" + name
        self.run(*tmux, "select-window", "-t", target)
        if pane is not None:
            self.run(*tmux, "select-pane", "-t", f"{target}.{pane}")
        active = self.run(
            *tmux,
            "display-message",
            "-p",
            "-t",
            session + ":",
            "#{window_name}:#{pane_index}",
        ).split(":")
        if active[0] != name or (pane is not None and active[1] != str(pane)):
            raise ValueError("Different terminal tab")

    def navigate(self, mode):
        # A fixed navigation message, consumed by the existing browser manager.
        wid = self.window("Dashboard navigation")
        self.run(
            "xprop", "-id", wid, "-f", "_STEAN_VIEW", "8s", "-set", "_STEAN_VIEW", mode
        )
        self.switch(2)
        state = Path(self.env["XDG_RUNTIME_DIR"]) / (
            "stean-surf-" + self.env["DISPLAY"].split(".")[0] + ".json"
        )
        wait_for(
            lambda: (
                json.loads(state.read_text())["mode"] == mode
                and mode not in self.run("xprop", "-id", wid, "_STEAN_VIEW")
            ),
            seconds=5,
        )

    def show(self, name):
        if not enabled(name, self.role):
            raise ValueError("Unknown action for this guest")
        current, size = self.workspace()
        if name == "status":
            return current, size
        if name in ("prev", "next"):
            self.switch((current + (1 if name == "next" else -1)) % 4)
        elif name == "kiosk":
            self.switch(1)
        elif name in ("repos", "kpi", "resources"):
            title = {
                "repos": RIGHT["repos"],
                "kpi": RIGHT["kpi"],
                "resources": "Console resources"
                if self.role == "left"
                else "Resources",
            }[name]
            self.focus(title)
        elif name in BROWSER:
            self.navigate(BROWSER[name][0])
        else:
            self.switch(0)
            if name != "home":
                for title in (AGENTS, self.primary):
                    self.fullscreen(title, False)
                title = self.primary
                if name in ("agents", "activity", "agent-full"):
                    title = AGENTS
                    if name != "agent-full":
                        self.tab("codex-agents", name.title())
                elif name in OBSERVE:
                    self.tab("observe", OBSERVE[name], 2 if name == "podman" else 0)
                elif name == "controls":
                    title = "Deck controls"
                self.focus(title)
                if name in ("wide", "agent-full"):
                    self.fullscreen(title, True)
        return self.workspace()


def main(name):
    role = socket.gethostname().partition(".")[0]
    if not enabled(name, role):
        raise SystemExit("Unsupported Stean view")
    try:
        index, size = Desktop(role, local_display()).show(name)
        print(f"STEAN-VIEW {name} {role} {index + 1} {size}")
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        StopIteration,
        subprocess.SubprocessError,
    ):
        print(f"STEAN-VIEW {name} {role} unavailable")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
