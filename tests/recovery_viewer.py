"""Explicit viewer-only recovery exercises. Send no text to a terminal or an RDP client."""

import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

VIEWER = Path("/opt/stean/modules/desktop/viewer")
WORK = "remote-ssh:Hosts"
ROLES = ("left", "right")
TITLES = {"Left RDP", "Right RDP", "SSH Workbench"}


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def read(*args):
    return subprocess.check_output(
        args, text=True, timeout=5, stderr=subprocess.DEVNULL
    ).strip()


def wait(test, seconds=25, interval=0.23):
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        try:
            if test():
                return round(time.monotonic() - start, 2)
        except (FileNotFoundError, subprocess.CalledProcessError, ProcessLookupError):
            pass
        time.sleep(interval)
    raise RuntimeError("Viewer recovery deadline exceeded")


def pid(unit):
    return int(read("systemctl", "--user", "show", unit, "-p", "MainPID", "--value"))


def child(parent, name):
    if parent <= 1:
        return 0
    path = Path(f"/proc/{parent}/task/{parent}/children")
    ids = [
        int(n)
        for n in path.read_text().split()
        if Path(f"/proc/{n}/comm").read_text().strip() == name
    ]
    require(len(ids) <= 1, "Multiple supervised clients")
    return ids[0] if ids else 0


def terminate(ident, name, selector):
    require(ident > 1, "No client to interrupt")
    fd = os.pidfd_open(ident)
    try:
        path = Path(f"/proc/{ident}")
        require(
            path.stat().st_uid == os.getuid()
            and (path / "comm").read_text().strip() == name
            and selector.encode() in (path / "cmdline").read_bytes().split(b"\0"),
            "Unexpected client identity",
        )
        signal.pidfd_send_signal(fd, signal.SIGTERM)
    finally:
        os.close(fd)


def panes():
    rows = read(
        "tmux",
        "-N",
        "list-panes",
        "-t",
        WORK,
        "-F",
        "#{@remote_target} #{pane_id} #{pane_pid} #{@remote_state} #{@remote_retry} #{pane_dead}",
    ).splitlines()
    result = {}
    for row in rows:
        role, key, wrapper, phase, retry, dead = row.split()
        require(role in ROLES and dead == "0", "Unready shell wrapper")
        result[role] = (key, int(wrapper), phase, retry)
    require(
        set(result) == set(ROLES) and len(rows) == 2,
        "Expected one Workbench per target",
    )
    return result


def windows():
    titles = [row.split(None, 3)[-1] for row in read("wmctrl", "-l").splitlines()]
    return titles


def present():
    titles = windows()
    return all(titles.count(title) == 1 for title in TITLES)


def session():
    return read("loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value")


def unlocked():
    import keyring_state

    try:
        with keyring_state.serialized():
            return keyring_state.check().split()[0]
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return "starting"


def ready():
    return (
        present()
        and unlocked() == "ready"
        and all(
            pid(name) > 1
            for name in (
                "stean-desktop",
                "stean-workbench",
                "stean-terminal",
                "stean-tunnel",
            )
        )
        and all(
            row[2] in ("back", "live") and row[3] == "0" for row in panes().values()
        )
        and all(child(pid("stean-rdp@" + r), "xfreerdp") for r in ROLES)
    )


def safety():
    require(
        socket.gethostname().split(".")[0] == "viewer"
        and Path.home() == Path("/home/deck")
        and (VIEWER.parents[2] / ".persistent-workstation").is_file(),
        "Only the managed Ubuntu Viewer can run this check",
    )
    sys.path.insert(0, str(VIEWER))
    require(unlocked() == "ready", "Preserve a manual lock or inactive seat")
    require(
        not set(windows()) - TITLES - {"xfce4-panel", "Desktop"},
        "Leave additional viewer windows untouched",
    )
    require(
        read("tmux", "-N", "list-sessions", "-F", "#{session_name} #{session_attached}")
        == "remote-ssh 1",
        "Leave additional terminals untouched",
    )
    require(ready(), "Start from a healthy Viewer")


def transport(role):
    other = "right" if role == "left" else "left"
    before = panes()
    peers = {r: child(row[1], "ssh") for r, row in before.items()}
    terminate(peers[role], "ssh", "rdp-" + role)
    seen = []

    def returned():
        rows = panes()
        for key, row in rows.items():
            require(row[:2] == before[key][:2], "Pane or wrapper changed")
        require(
            child(rows[other][1], "ssh") == peers[other], "Healthy transport changed"
        )
        row = rows[role]
        if not seen or seen[-1] != row[2]:
            seen.append(row[2])
        return (
            row[2] == "back"
            and row[3] == "0"
            and child(row[1], "ssh") not in (0, peers[role])
        )

    seconds = wait(returned)
    require("offline" in seen, "Offline indicator not observed")
    after = seen[seen.index("offline") + 1 :]
    require(
        "pending" in after and "live" not in after,
        "Expected a fresh sample before indicating recovery",
    )
    return dict(seconds=seconds, phases=seen, peerPreserved=True)


def rdp(role, tunnel=False):
    other = "right" if role == "left" else "left"
    ids = {r: child(pid("stean-rdp@" + r), "xfreerdp") for r in ROLES}
    old = pid("stean-tunnel")
    if tunnel:
        terminate(old, "ssh", "rdp-left")
    else:
        terminate(ids[role], "xfreerdp", "/t:" + role.title() + " RDP")

    def returned():
        require(
            child(pid("stean-rdp@" + other), "xfreerdp") == ids[other],
            "Healthy RDP changed",
        )
        return (
            child(pid("stean-rdp@" + role), "xfreerdp") not in (0, ids[role])
            and (not tunnel or pid("stean-tunnel") not in (0, old))
            and present()
        )

    return dict(seconds=wait(returned, 45), peerPreserved=True, tunnel=tunnel)


def replace(unit):
    names = ("stean-desktop", "stean-terminal", "stean-workbench")
    old = pid(unit)
    require(unit in names and old > 1, "Unexpected service")
    if unit == "stean-terminal":
        read("wmctrl", "-c", "SSH Workbench")
    else:
        read("systemctl", "--user", "kill", "--kill-who=main", "--signal=TERM", unit)
    seconds = wait(lambda: pid(unit) not in (0, old) and ready(), 45, 0.45)
    return dict(seconds=seconds, restarted=True)


def keyring():
    # Use only the public Secret Service lock method. The existing host timer
    # remains the only source of the credential and the only recovery path.
    name = "gnome-keyring-daemon.service"
    original = pid(name)
    require(original > 1 and unlocked() == "ready", "Keep locked logins locked")
    service = "org.freedesktop.secrets"
    root = "/org/freedesktop/secrets"
    read(
        "busctl",
        "--user",
        "call",
        service,
        root,
        "org.freedesktop.Secret.Service",
        "Lock",
        "ao",
        "1",
        root + "/collection/login",
    )
    try:
        require(unlocked() == "manual-lock", "Deliberate lock not detected")
        start = time.monotonic()
        while time.monotonic() - start < 14:
            time.sleep(0.7)
            require(
                unlocked() == "manual-lock",
                "Manual lock did not survive the unlock timer",
            )
        held = round(time.monotonic() - start, 2)
    finally:
        # A daemon restart creates a new authorized invocation for the same seat.
        read("systemctl", "--user", "restart", name)
    require(pid(name) not in (0, original), "No new keyring daemon")
    return dict(
        manualSeconds=held,
        recoveredSeconds=wait(lambda: unlocked() == "ready", 35, 0.4),
    )


def relogin():
    old = session()
    require(
        read("loginctl", "show-session", old, "-p", "Service", "--value")
        == "lightdm-autologin",
        "Leave non-automatic logins untouched",
    )
    require(
        read("loginctl", "show-session", old, "-p", "LockedHint", "--value") == "no",
        "Preserve a locked session",
    )
    read("xfce4-session-logout", "--logout", "--fast")
    seconds = wait(lambda: session() not in (old, "") and ready(), 85, 0.65)
    require(
        read("loginctl", "show-session", session(), "-p", "Service", "--value")
        == "lightdm-autologin",
        "Expected automatic graphical login",
    )
    return dict(seconds=seconds, seatChanged=True)


def check(action):
    safety()
    start_panes = panes()
    initial = read("xdotool", "getactivewindow", "getwindowname")
    if action in ("ssh-left", "ssh-right"):
        report = transport(action[4:])
    elif action in ("rdp-left", "rdp-right", "tunnel"):
        report = rdp("right" if action == "rdp-right" else "left", action == "tunnel")
    elif action in ("desktop", "terminal", "workbench"):
        report = replace("stean-" + action)
    elif action == "keyring":
        report = keyring()
    elif action == "relogin":
        report = relogin()
    elif action == "status":
        return {"ready": True}
    else:
        raise ValueError("Unknown recovery exercise")
    wait(ready, 40)
    if initial in TITLES:
        read("wmctrl", "-a", initial)
    end = panes()
    require(
        all(start_panes[r][:2] == end[r][:2] for r in ROLES),
        "Workbench identity changed",
    )
    report["panesPreserved"] = True
    return report


if __name__ == "__main__":
    os.environ.update(
        DISPLAY=":0",
        XAUTHORITY=str(Path.home() / ".Xauthority"),
        XDG_RUNTIME_DIR=f"/run/user/{os.getuid()}",
        DBUS_SESSION_BUS_ADDRESS=f"unix:path=/run/user/{os.getuid()}/bus",
    )
    print(json.dumps(check(sys.argv[1])))
