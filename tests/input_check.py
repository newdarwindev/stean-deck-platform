"""Explicit input test. Send events only into a shared GtkVNC on a private Xvfb."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
WINDOW = Path(__file__).with_name("input_window.py").read_bytes()
TITLE = "Stean Deck · Workstation"


def remote(role, command):
    if role == "viewer":
        return "env NO_AT_BRIDGE=1 DISPLAY=:0 " + command
    if role not in ("left", "right"):
        raise ValueError("Only the two dashboard guests accept RDP input")
    return (
        """d=$(sudo -Hu operator sed -n 's/^DISPLAY=//p' /run/user/$(id -u operator)/stean-ui.env)
sudo -Hu operator env NO_AT_BRIDGE=1 DISPLAY="$d" """
        + command
    )


def point(role, w, h):
    if role not in {"viewer", "left", "right"}:
        raise ValueError("Unknown input check role")
    if role == "viewer":
        return w // 2, int(h * 0.86)
    # Aim at the centre of the active RDP area, clear of the border and panel.
    return (w // 4 if role == "left" else w * 3 // 4), (h * 72 // 100) // 2


def run(*cmd):
    return subprocess.check_output(
        [str(s) for s in cmd], timeout=5, text=True, stderr=subprocess.DEVNULL
    ).strip()


def until(test, seconds=4):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = test()
            if result:
                return result
        except subprocess.CalledProcessError:
            pass
        time.sleep(0.13)
    raise TimeoutError("Expected input state did not appear")


@contextmanager
def child(*command):
    process = subprocess.Popen(command)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def probe(guest, role, width, height):
    tag = secrets.token_hex(6)
    prefix = "Stean input " + tag
    fraction = 0.86 if role == "viewer" else 0.5
    x, y = point(role, width, height)

    def visible(suffix=""):
        rows = guest(role, remote(role, "wmctrl -l"), timeout=4)
        return any(line.endswith(prefix + suffix) for line in rows.splitlines())

    def arrived():
        pos = guest("viewer", remote("viewer", "xdotool getmouselocation"), timeout=4)
        coords = re.match(r"x:(\d+) y:(\d+)", pos)
        if coords and abs(int(coords[1]) - x) < 5 and abs(int(coords[2]) - y) < 5:
            return True
        run("xdotool", "mousemove", x - 8, y)
        time.sleep(0.12)
        run("xdotool", "mousemove", x, y)
        return False

    with ThreadPoolExecutor(max_workers=1) as pool:
        app = pool.submit(
            guest, role, remote(role, f"python3 - {tag} {fraction}"), WINDOW, timeout=25
        )
        until(visible)
        until(arrived, 5)
        if not visible():
            raise RuntimeError("Input test window closed early")
        run("xdotool", "click", "1")
        until(lambda: visible(" clicked"))
        time.sleep(0.25)
        run("xdotool", "click", "--repeat", "2", "--delay", "175", "4")
        until(lambda: visible(" scrolled"))
        front = guest(
            role, remote(role, "xdotool getactivewindow getwindowname"), timeout=4
        )
        if front != prefix + " scrolled":
            raise RuntimeError("Input receiver lost keyboard focus")
        time.sleep(0.2)
        run("xdotool", "keydown", "Left")
        time.sleep(0.12)
        run("xdotool", "keyup", "Left")
        response = json.loads(app.result())
        if not all(response.get(k) for k in ("wheel", "click", "keyboard")):
            raise ValueError(f"Incomplete {role} input response {response}")
        print(json.dumps(dict(role=role, requested=[x, y], **response)), flush=True)


def exercise(guest, workspace):
    if (
        not re.fullmatch(r":[1-9][0-9]*", os.environ.get("DISPLAY", ""))
        or os.environ.get("STEAN_PRIVATE_TEST") != "1"
    ):
        raise RuntimeError("Use a dedicated Xvfb")
    width, height = map(int, run("xdotool", "getdisplaygeometry").split())
    with child("xfwm4", "--compositor=off"):
        until(lambda: "Xfwm" in run("wmctrl", "-m"))
        run("wmctrl", "-n", workspace + 1)
        with child(
            sys.executable,
            str(ROOT / "modules/desktop/console.py"),
            "viewer",
            "--shared",
        ):
            wid = until(
                lambda: next(
                    (
                        s.split()[0]
                        for s in run("wmctrl", "-l").splitlines()
                        if s.endswith(TITLE)
                    ),
                    None,
                )
            )
            time.sleep(0.8)
            run("wmctrl", "-s", workspace)
            run("wmctrl", "-ia", wid)
            until(lambda: run("xdotool", "getactivewindow", "getwindowname") == TITLE)
            original = guest(
                "viewer", remote("viewer", "xdotool getmouselocation"), timeout=4
            )
            coords = re.match(r"x:(\d+) y:(\d+)", original)
            try:
                for role in ("viewer", "left", "right"):
                    probe(guest, role, width, height)
            finally:
                if coords:
                    run("xdotool", "mousemove", coords[1], coords[2])
                    time.sleep(0.2)


def main():
    from acceptance import guest, PROFILE, STATE

    if sys.argv[1:] == ["--isolated"]:
        exercise(guest, PROFILE["host"]["workspace"])
        return
    from launch_viewer import attached
    from qualify import receipt
    from fingerprint import fingerprint

    if (
        PROFILE.get("host", {}).get("runtime") != "persistent"
        or receipt(STATE)["sourceSHA256"] != fingerprint(ROOT)
        or not attached()
    ):
        raise RuntimeError("Launch the accepted Strix workstation first")
    lock = Path(os.environ["XDG_RUNTIME_DIR"]) / "stean-display-test.lock"
    with lock.open("a") as stream, tempfile.TemporaryDirectory(dir=STATE) as home:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guest(
            "viewer",
            "DISPLAY=:0 python3 /opt/stean/modules/desktop/viewer/input_seat.py",
        )
        w, h = map(
            int, guest("viewer", "DISPLAY=:0 xdotool getdisplaygeometry").split()
        )
        env = dict(
            HOME=home,
            XDG_RUNTIME_DIR=home,
            STEAN_PRIVATE_TEST="1",
            LANG="C.UTF-8",
            NO_AT_BRIDGE="1",
            GDK_BACKEND="x11",
            GIO_USE_VFS="local",
            LIBGL_ALWAYS_SOFTWARE="1",
            SDP_STATE=str(STATE),
            PATH="/usr/local/bin:/usr/bin:/bin",
        )
        subprocess.run(
            [
                "dbus-run-session",
                "--",
                "xvfb-run",
                "-a",
                f"--server-args=-screen 0 {w}x{h}x24 -nolisten tcp",
                sys.executable,
                __file__,
                "--isolated",
            ],
            env=env,
            check=True,
            timeout=115,
        )
        until(attached)
        print("Primary workstation remains connected")


if __name__ == "__main__":
    os.umask(0o077)
    main()
