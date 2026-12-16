"""Check real X11 windows, native pages and tmux panes in the signed-in guest."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlsplit

from Xlib import display as x11
from Xlib.error import XError

BASE = Path("/opt/stean/modules/monitoring")
NAV_STRIP = 40
sys.path[:0] = [str(BASE), str(BASE / "left")]
from browser import BOARD, CONFIG, browser_frames
from layout import actual_frame, command, display_area, extents, target_frames, windows


def wait(probe, description, seconds=35):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = probe()
            if result:
                return result
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, XError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Timed out checking {description}")


def geometry(role):
    expected = target_frames(role, display_area())

    def positions():
        ids = windows()
        actual = {title: actual_frame(ids[title]) for title in expected}
        return actual if actual == expected else False

    return wait(positions, f"{role} inner frames", 20)


def property_value(window, name):
    x = x11.Display()
    try:
        frame = x.create_resource_object("window", int(window, 16))
        prop = frame.get_full_property(x.intern_atom(name), 0)
        if prop and isinstance(prop.value, bytes):
            return prop.value.decode().rstrip("\0")
        return prop.value[0] if prop and len(prop.value) else ""
    finally:
        x.close()


def monitor(expected, environment=None):
    def observed():
        window = windows()["Langfuse Monitor"]
        state = json.loads(property_value(window, "_STEAN_MONITOR_STATE"))
        if state["status"] == expected and state["rows"]:
            if environment is None or state["environment"] == environment:
                return state

    return wait(observed, f"monitor {expected}", 22)


def interaction():
    window = windows()["Langfuse Monitor"]
    command("wmctrl", "-ia", window)
    x, y, _, _ = actual_frame(window)
    left, _, top, _ = extents(window)
    time.sleep(0.3)

    def click_environment(target, count=1):
        # The Bazzite RDP workspace is 636x572. On this compact Gtk layout the
        # environment chips occupy the right side of the second controls row;
        # the old x=84,y=36 click hit the activity chart instead. Scale the
        # two known chips with the live monitor frame so the check works at
        # the Deck's built-in remote resolution.
        x, y, width, height = actual_frame(window)
        left, _, top, _ = extents(window)
        horizontal = {"codex-cli-direct": 0.50, "default": 0.70}.get(target)
        if horizontal is None:
            raise ValueError("Unsupported environment probe target")
        command(
            "xdotool",
            "mousemove",
            str(x + left + int(width * horizontal)),
            str(y + top + int(height * 0.30)),
            "click",
            "--repeat",
            str(count),
            "1",
        )

    def sample():
        return json.loads(property_value(window, "_STEAN_MONITOR_STATE"))

    if sample()["environment"] != "codex-cli-direct":
        click_environment("codex-cli-direct")
    initial = monitor("LIVE", "codex-cli-direct")
    click_environment("default")

    def alternate():
        state = sample()
        if state["environment"] == "default" and state["status"] in ("LIVE", "EMPTY"):
            return state

    try:
        other = wait(alternate, "alternate environment", 30)
    finally:
        if sample()["environment"] == "default":
            click_environment("codex-cli-direct")
    restored = monitor("LIVE", initial["environment"])
    x, y, width, height = actual_frame(window)
    left, _, top, _ = extents(window)
    command(
        "xdotool",
        "mousemove",
        str(x + left + int(width * 0.18)),
        str(y + top + int(height * 0.45)),
        "click",
        "--repeat",
        "2",
        "1",
    )
    time.sleep(0.4)
    modal = windows().get("Observation")
    assert modal, "Double-clicking a real observation did not open the detail dialog"
    command("wmctrl", "-ic", modal)
    return {
        "alternateRows": other["rows"],
        "restoredEnvironment": restored["environment"],
        "detailDialog": True,
    }


def authenticated_profiles():
    routes = json.loads((CONFIG / "browser.json").read_text())
    sessions = []
    for name, url in routes.items():
        cookie = CONFIG / (name + ".cookies")
        assert cookie.stat().st_mode & 0o077 == 0
        sessions.append(
            {
                fields[6]
                for line in cookie.read_text().splitlines()
                for fields in [line.split("\t")]
                if len(fields) == 7 and "session-token" in fields[5]
            }
        )
        assert sessions[-1], "Browser profile has no session cookie"
        uri = urlsplit(url)
        authenticated = command(
            "curl",
            "-fsS",
            "--max-time",
            "5",
            "--cookie",
            str(cookie),
            f"{uri.scheme}://{uri.netloc}/api/auth/session",
        )
        assert json.loads(authenticated).get("user"), (
            "Browser session could not authenticate"
        )
    assert sessions[0].isdisjoint(sessions[1])
    return routes


def native():
    from browsers import rectangles, runtime, STRIP
    from layout import workarea
    from native_ui import package, browser_path

    routes = authenticated_profiles()
    root = runtime()
    for name in routes:
        path = browser_path(root.parent, os.environ["DISPLAY"], name).with_suffix(".js")
        contents = path.read_text()
        assert not path.stat().st_mode & 0o077
        assert all(
            package().langfuse_preferences(url, 30000) in contents
            for url in routes.values()
        )

    def pair():
        state = json.loads(root.with_suffix(".json").read_text())
        ids = state["windows"]
        if len(ids) != 2 or not all(ids) or len(set(ids)) != 2:
            return None
        x, y, w, h = workarea()
        frames = rectangles(w, h - STRIP)
        single = {
            "traces": 0,
            "sessions": 1,
            "board": 0,
            "activity": 0,
            "report": 1,
            "portal": 0,
            "trace": 0,
        }.get(state["mode"])
        pids = set()
        if actual_frame(state["toolbar"]) != (x, y, w, STRIP):
            return None
        for index, wid in enumerate(ids):
            pid = property_value(wid, "_NET_WM_PID")
            if not pid or Path(f"/proc/{pid}/comm").read_text().strip() != "surf":
                return None
            pids.add(int(pid))
            if property_value(wid, "_NET_WM_DESKTOP") != 2:
                return None
            if single is not None and index != single:
                continue
            uri = property_value(wid, "_SURF_URI")
            if not uri or uri == "about:blank":
                return None
            dx, dy, width, height = (
                frames[index] if single is None else (0, 0, w, h - STRIP)
            )
            if actual_frame(wid) != (x + dx, y + dy + STRIP, width, height):
                return None
        if len(pids) == 2:
            return {
                "mode": state["mode"],
                "browsers": len(pids),
                "authenticated": len(routes),
                "nativeRefreshMs": 30000,
            }

    return wait(pair, "packaged dashboard pair", 40)


def browsers():
    routes = authenticated_profiles()
    task = [sys.executable, str(BASE / "left/browser.py")]
    managed = Path("/opt/stean/.persistent-workstation").exists()
    if managed:
        display = os.environ["DISPLAY"].replace("/", "_")
        state = Path(os.environ["XDG_RUNTIME_DIR"]) / f"stean-surf-{display}.json"
        # Enrolled hosts route this command to the persistent browser manager;
        # the short-lived client exits after requesting the native view.
        subprocess.run(task, stdout=subprocess.DEVNULL, check=True, timeout=8)
        process = None
    else:
        process = subprocess.Popen(task, stdout=subprocess.DEVNULL)
        state = (
            Path(os.environ["XDG_RUNTIME_DIR"])
            / f"stean-browser-{os.environ['DISPLAY']}.json"
        )

    def ids():
        if process is not None and process.poll() is not None:
            raise RuntimeError("Browser supervisor exited")
        value = json.loads(state.read_text())
        windows = value.get("windows", []) if managed else value
        if managed and value.get("mode") not in ("native", "portal"):
            return None
        return windows if all(windows) else None

    def native():
        actual = ids()
        if actual:
            urls = [property_value(window, "_SURF_URI") for window in actual]
            if urls == [routes["diagnostics"], routes["sessions"]]:
                area = display_area()
                if managed:
                    from native_ui import geometry, package

                    x, y, width, height = area
                    expected = [
                        (x + dx, y + dy + NAV_STRIP, frame_width, frame_height)
                        for dx, dy, frame_width, frame_height in geometry(
                            width, height - NAV_STRIP, package().pane_geometries
                        )
                    ]
                else:
                    expected = browser_frames(area)
                if [actual_frame(window) for window in actual] == expected:
                    return actual

    try:
        initial = wait(native, "authenticated diagnostic and session views", 35)
        original_pid = property_value(initial[0], "_NET_WM_PID")
        sessions_pid = property_value(initial[1], "_NET_WM_PID")
        assert original_pid and sessions_pid
        command("wmctrl", "-ic", initial[0])

        def reopened():
            replacement = ids()
            if replacement:
                owner = property_value(replacement[0], "_NET_WM_PID")
                if owner and owner != original_pid:
                    return replacement

        restarted = wait(reopened, "closed diagnostic pane replacement", 32)
        assert property_value(restarted[1], "_NET_WM_PID") == sessions_pid
        assert wait(native, "replacement diagnostic view", 12) == restarted
        subprocess.run(task + ["--home"], check=True, timeout=8)
        home = CONFIG / "desktop-home.html"

        def local_home():
            current = ids()
            if (
                current
                and property_value(current[0], "_SURF_URI") == home.as_uri()
                and any("Stean Dashboard Home" in title for title in windows())
            ):
                return True

        wait(local_home, "local dashboard home", 15)
        assert f'src="{BOARD}"' in home.read_text()
        return {
            "projects": [urlsplit(value).path for value in routes.values()],
            "reopened": True,
            "home": True,
        }
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=8)


def recover_pane():
    target = "observe:Overview.3"

    def pane():
        value = command(
            "tmux", "display-message", "-p", "-t", target, "#{pane_pid} #{pane_dead}"
        )
        return tuple(map(int, value.split()))

    pid, dead = pane()
    assert dead == 0
    os.kill(pid, 15)
    return wait(
        lambda: pane()[0] != pid and pane()[1] == 0, "observer pane recovery", 22
    )


mode, *args = sys.argv[1:]
operations = {
    "frames": geometry,
    "monitor": monitor,
    "browsers": browsers,
    "native": native,
    "interaction": interaction,
    "recover": recover_pane,
}
print(json.dumps(operations[mode](*args)))
