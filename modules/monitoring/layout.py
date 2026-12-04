"""Tile managed X11 frames in their guest workarea without activating a window."""

import re
import socket
import subprocess
import time


def positions(role, w, h):
    if role == "right":
        lower = (h - min(h // 12, 68) - 24) * 35 // 100
        upper = h - lower - 24
        frames = {
            "STRIX OBSERVE": (0, 12, 0, w - 24, upper),
            "Codex Agents": (0, 12, upper + 12, w - 24, lower),
        }
        panels = ["Resources", "Repositories and Actions", "Engineering KPIs"]
        if w >= 1850 and h >= 840:
            frames.update(
                zip(
                    panels,
                    [
                        (1, w - 490, 0, 490, h - 278),
                        (1, 0, 0, w - 490, h - 278),
                        (1, 0, h - 278, w, 278),
                    ],
                )
            )
        else:
            frames.update({name: (i, 0, 0, w, h) for i, name in enumerate(panels, 1)})
        return frames
    lower = min(224, round(h * 0.22))
    return {
        "Console resources": (3, 0, 0, w, h),
        "Langfuse Monitor": (0, 8, 8, min(w - 16, round(w * 0.76)), h - lower - 48),
        "Codex Agents": (0, 24, h - lower - 12, w - 48, lower),
    }


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL)


def workarea():
    for line in output("wmctrl", "-d").splitlines():
        if line.split()[1] == "*":
            return tuple(
                map(int, re.search(r"WA: (\d+),(\d+) (\d+)x(\d+)", line).groups())
            )
    raise ValueError("No active guest workspace")


def fit(wid, origin, frame):
    workspace, x, y, w, h = frame
    props = output(
        "xprop",
        "-id",
        wid,
        "_NET_FRAME_EXTENTS",
        "_NET_WM_DESKTOP",
        "WM_NORMAL_HINTS",
        "_NET_WM_STATE",
    )
    match = re.search(r"EXTENTS\(CARDINAL\) = (\d+), (\d+), (\d+), (\d+)", props)
    if "_NET_WM_STATE_MAXIMIZED_" in props:
        subprocess.run(
            ["wmctrl", "-ir", wid, "-b", "remove,maximized_vert,maximized_horz"],
            check=True,
        )
        return False
    if not match:
        return False
    l, r, t, b = map(int, match.groups())
    if "resize increment" in props:
        subprocess.run(["xprop", "-id", wid, "-remove", "WM_NORMAL_HINTS"], check=True)
    if f"_NET_WM_DESKTOP(CARDINAL) = {workspace}\n" not in props:
        subprocess.run(["wmctrl", "-ir", wid, "-t", str(workspace)], check=True)
    geom = (x + origin[0], y + origin[1], max(1, w - l - r), max(1, h - t - b))
    subprocess.run(
        ["wmctrl", "-ir", wid, "-e", "0," + ",".join(map(str, geom))], check=True
    )
    return True


def main():
    last = {}
    while True:
        try:
            x, y, w, h = workarea()
            frames = positions(socket.gethostname().split(".")[0], w, h)
            seen = {}
            for line in output("wmctrl", "-l").splitlines():
                parts = line.split(None, 3)
                if len(parts) < 4 or parts[3] not in frames:
                    continue
                wid, _, _, title = parts
                frame = frames[title]
                sig = (x, y, frame)
                if last.get(wid) == sig or fit(wid, (x, y), frame):
                    seen[wid] = sig
            last = seen
        except (OSError, ValueError, subprocess.SubprocessError):
            last = {}
        time.sleep(1)


if __name__ == "__main__":
    main()
