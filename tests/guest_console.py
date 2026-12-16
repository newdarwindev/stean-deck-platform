"""Probe the local graphical seat and its live Conky windows."""

import json
import tempfile
from pathlib import Path
import re
import subprocess
import sys
import time


def run(*args, stderr=None):
    return subprocess.check_output(args, text=True, stderr=stderr).strip()


def prop(session, name):
    return run("loginctl", "show-session", session, "-p", name, "--value")


def local_display():
    assert (
        run("loginctl", "show-seat", "seat0", "-p", "CanGraphical", "--value") == "yes"
    )
    for row in run("loginctl", "list-sessions", "--no-legend").splitlines():
        session, _uid, user, seat, *_ = row.split()
        if user == "operator" and seat == "seat0":
            display = prop(session, "Display")
            if display and prop(session, "Service") == "lightdm-autologin":
                return display
    raise AssertionError("LightDM has no operator session on seat0")


def check_pressure():
    script = """
import os
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, "/opt/stean/modules/monitoring/system")
from console_storage import volume_line

directory = Path(sys.argv[1])
subprocess.run(("mount", "-t", "tmpfs", "-o", "size=16m", "tmpfs", directory), check=True)
try:
    stat = os.statvfs(directory)
    size = stat.f_blocks * stat.f_frsize
    device = {"name": "fixture", "fstype": "tmpfs"}
    with (directory / "payload").open("wb") as payload:
        for percent, expected in [(89, ""), (92, "WARNING"), (97, "URGENT")]:
            os.posix_fallocate(payload.fileno(), 0, size * percent // 100)
            result = volume_line(device, str(directory), 0).split()
            assert (result[3] if len(result) > 3 else "") == expected, result
finally:
    subprocess.run(("umount", directory), check=True)
"""
    with tempfile.TemporaryDirectory(prefix="stean-console-pressure-") as path:
        subprocess.run(
            ("unshare", "--mount", "python3", "-c", script, path),
            check=True,
            timeout=15,
        )
    return [90, 95]


def check_browser(x):
    config = Path("/home/operator/.config/stean")
    routes = json.loads((config / "browser.json").read_text())
    expected = {json.dumps(routes[name]) for name in ("diagnostics", "sessions")}
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        try:
            rows = [row.split(maxsplit=3) for row in x("wmctrl", "-l").splitlines()]
            urls = {
                x("xprop", "-id", row[0], "_SURF_URI").rpartition(" = ")[2]
                for row in rows
                if len(row) >= 2 and row[1] == "3"
            }
            if expected.issubset(urls):
                return {"workspace": 4, "panes": ["diagnostics", "sessions"]}
        except subprocess.CalledProcessError:
            pass
        time.sleep(1)
    raise AssertionError("Local dashboard panes did not open on workspace 4")


def check(role, prefix):
    def x(*args):
        return run(*prefix, *args, stderr=subprocess.DEVNULL)

    def windows(expected):
        deadline = time.monotonic() + 22
        while time.monotonic() < deadline:
            results = {}
            try:
                rows = x("wmctrl", "-lG").splitlines()
            except subprocess.CalledProcessError:
                time.sleep(1)
                continue
            for line in rows:
                values = line.split(maxsplit=7)
                if len(values) == 8 and values[-1] in expected:
                    ident, desktop, _left, _top, width, _height, _host, title = values
                    if int(width) != expected[title]:
                        continue
                    try:
                        properties = x("xprop", "-id", ident, "_NET_WM_STATE")
                        geometry = x("xwininfo", "-id", ident)
                    except subprocess.CalledProcessError:
                        continue
                    assert desktop == "-1" or "_NET_WM_STATE_STICKY" in properties
                    left = re.search(r"Absolute upper-left X:\s+(-?\d+)", geometry)
                    results[title] = {"x": int(left.group(1)), "width": int(width)}
            if set(results) == set(expected):
                return results
            time.sleep(1)
        raise AssertionError(f"{role} missing local panels: {expected}")

    geometry = x("xrandr", "--query")
    output = re.search(r"^(\S+) connected", geometry, re.MULTILINE).group(1)
    previous = re.search(r"^\s+(\d+x\d+)\s+[^\n]*\*", geometry, re.MULTILINE).group(1)
    result = {"initialMode": previous, "kernel": run("uname", "-r")}
    mode_path = Path("/home/operator/.config/stean/console-mode")
    original_mode = (
        (mode_path.read_text().strip() or None) if mode_path.exists() else None
    )

    def select(mode):
        x("python3", "/opt/stean/modules/monitoring/console.py", "left", "--mode", mode)

    try:
        x("xrandr", "--output", output, "--mode", "1920x1200")
        if role == "right":
            panels = windows({"Stean Resources": 480, "Stean Repositories": 1375})
            resource = panels["Stean Resources"]
            repositories = panels["Stean Repositories"]
            assert resource["width"] == 480 and repositories["width"] == 1375, panels
            assert repositories["x"] + repositories["width"] <= resource["x"], panels
            result["panels"] = panels
            inventory = x(
                "python3", "/opt/stean/modules/runner/view.py", "--repositories"
            ).splitlines()
            assert any(line.startswith("stean/checks ") for line in inventory), (
                inventory
            )
            result["repositoryInventory"] = inventory[-1]
        else:
            select("auto")
            result["expanded"] = windows({"Stean Console · expanded": 480})
            x("xrandr", "--output", output, "--mode", "1024x768")
            result["compact"] = windows({"Stean Console · compact": 340})
            select("expanded")
            result["override"] = windows({"Stean Console · expanded": 480})
            select("compact")
            windows({"Stean Console · compact": 340})
    finally:
        if role == "left":
            if original_mode is None:
                x("rm", "-f", str(mode_path))
            else:
                select(original_mode)
        x("xrandr", "--output", output, "--mode", previous)
    if role == "left":
        path = "/opt/stean/modules/monitoring/system/"
        storage = x("python3", path + "console_storage.py").splitlines()
        assert any("/var/lib/rancher/k3s/storage " in line for line in storage), storage
        assert any(line.endswith("unmounted") for line in storage), storage
        assert any(line.startswith("USB  ") for line in storage), storage
        summary = x("python3", path + "summary.py")
        assert "SMART" in summary, summary
        result["storage"] = storage
        swaps = run("swapon", "--noheadings", "--bytes", "--show=NAME,SIZE")
        sizes = dict(line.split() for line in swaps.splitlines())
        result["swapBytes"] = int(sizes["/var/lib/stean/left.swap"])
        assert result["swapBytes"] >= 3_000_000_000
        result["capacityAlertBands"] = check_pressure()
        result["browser"] = check_browser(x)
    return result


if __name__ == "__main__":
    display = local_display()
    operator = [
        "sudo",
        "-Hu",
        "operator",
        "env",
        f"DISPLAY={display}",
        "XAUTHORITY=/home/operator/.Xauthority",
    ]
    print(json.dumps({"display": display, **check(sys.argv[1], operator)}))
