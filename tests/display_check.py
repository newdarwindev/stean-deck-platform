"""Opt-in live X11/QMP resolution gate for an accepted Strix installation."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules" / p) for p in ("monitoring", "desktop/viewer")]
from layout import positions
from edge_panels import misplaced

MODES = ((1280, 800), (1365, 769), (1920, 1080), (1920, 1200), (2560, 1600))
MEASURE = (ROOT / "tests/frames.py").read_bytes()
COMMAND = "DISPLAY=:0 python3 - --viewer --details"
INNER = """uid=$(id -u operator)
d=$(sudo -Hu operator sed -n 's/^DISPLAY=//p' /run/user/$uid/stean-ui.env)
sudo -Hu operator env DISPLAY="$d" python3 - --details"""
RESIZE = "DISPLAY=:0 python3 /opt/stean/modules/desktop/viewer/resize.py"


def compare(outer, role, data):
    width, height = data["screen"]
    _, _, _, full_width, full_height = outer[role.title() + " RDP"]
    # FreeRDP reserves the two-pixel Xfwm borders and negotiates even
    # desktop extents. The outer rectangles still tile to the last pixel.
    for inside, outside in [(width, full_width), (height, full_height)]:
        if outside - inside not in (4, 5):
            raise ValueError(f"Unexpected {role} RDP client extent {inside}/{outside}")
    expected = positions(role, width, height)
    if role == "left":
        expected["Dashboard navigation"] = (2, 0, 0, width, 40)
    for title, frame in expected.items():
        actual = data["frames"].get(title)
        if actual != list(frame):
            raise ValueError(f"{role} {title} actual {actual}, expected {frame}")
    if misplaced(data["panels"], height):
        raise ValueError(f"An Xfce panel covers the {role} display")
    return {"screen": data["screen"], "frames": data["frames"]}


def verify(guest, pixels, size):
    view = json.loads(guest("viewer", COMMAND, MEASURE, timeout=12))
    if tuple(view["screen"]) != size or misplaced(view["panels"], size[1]):
        raise ValueError(f"Viewer not settled at {size}")
    outer = view["frames"]
    result = dict(screen=size, frames=outer)

    def measure(role):
        data = json.loads(guest(role, INNER, MEASURE, timeout=12))
        return role, compare(outer, role, data)

    with ThreadPoolExecutor(2) as pool:
        result.update(pool.map(measure, ["left", "right"]))
    framebuffer = pixels(outer)
    if (framebuffer["width"], framebuffer["height"]) != size:
        raise ValueError("QEMU and X11 have different display geometry")
    result["colorsByFrame"] = framebuffer["colorsByFrame"]
    return result


def matrix(guest, pixels):
    def geometry():
        return tuple(
            map(int, guest("viewer", "DISPLAY=:0 xdotool getdisplaygeometry").split())
        )

    def resize(size):
        guest("viewer", f"{RESIZE} {size[0]} {size[1]}", timeout=12)

    original = geometry()
    try:
        for size in [s for s in MODES if s != original] + [original]:
            resize(size)
            deadline = time.monotonic() + 40
            time.sleep(3)
            while True:
                try:
                    result = verify(guest, pixels, size)
                    print(json.dumps(result), flush=True)
                    break
                except (
                    subprocess.SubprocessError,
                    ValueError,
                    KeyError,
                    AssertionError,
                ):
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(1.25)
    finally:
        resize(original)
        if geometry() != original:
            raise RuntimeError("Could not restore the original viewer resolution")
        print("Restored viewer", *original, flush=True)


if __name__ == "__main__":
    from acceptance import guest, STATE, PROFILE, inspect_framebuffer
    from launch_viewer import attached
    from qualify import receipt
    from fingerprint import fingerprint

    if (
        PROFILE.get("host", {}).get("runtime") != "persistent"
        or receipt(STATE)["sourceSHA256"] != fingerprint(ROOT)
        or not attached()
    ):
        sys.exit("Launch the accepted and synchronized Strix installation first")
    os.umask(0o077)
    lock = Path(os.environ["XDG_RUNTIME_DIR"]) / "stean-display-test.lock"
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        matrix(guest, lambda frames: inspect_framebuffer(STATE, frames))
