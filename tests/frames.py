"""Measure outer rectangles from the X server (wmctrl offsets vary by WM)."""

import json
import re
import subprocess
import sys


def command(*args):
    return subprocess.check_output(args, text=True)


def frames():
    result = {}
    for row in command("wmctrl", "-l").splitlines():
        fields = row.split(None, 3)
        if len(fields) < 4 or fields[1] == "-1":
            continue
        wid, workspace, _, title = fields
        info = command("xwininfo", "-id", wid)
        ext = command("xprop", "-id", wid, "_NET_FRAME_EXTENTS").partition("=")[2]
        if not ext:
            continue
        l, r, t, b = map(int, ext.split(","))
        x, y, w, h = [
            int(re.search(key + r":\s+(-?\d+)", info)[1])
            for key in (
                "Absolute upper-left X",
                "Absolute upper-left Y",
                "Width",
                "Height",
            )
        ]
        result[title] = [int(workspace), x - l, y - t, w + l + r, h + t + b]
    return result


if __name__ == "__main__":
    result = frames()
    if "--viewer" in sys.argv:
        lines = command("wmctrl", "-l").splitlines()
        active = next(
            line
            for line in command("wmctrl", "-d").splitlines()
            if line.split()[1] == "*"
        )
        x, y, w, h = map(
            int, re.search(r"WA: (\d+),(\d+) (\d+)x(\d+)", active).groups()
        )
        split = w // 2
        top = h * 72 // 100
        for title, expected in (
            ("Left RDP", [x, y, split, top]),
            ("Right RDP", [x + split, y, w - split, top]),
            ("SSH Workbench", [x, y + top, w, h - top]),
        ):
            assert sum(title in line for line in lines) == 1, (title, lines)
            match = next(rect for name, rect in result.items() if title in name)
            assert match[1:] == expected, (title, match, expected)
    if "--details" in sys.argv:
        width, height = map(int, command("xdotool", "getdisplaygeometry").split())
        allowed = {
            "Left RDP",
            "Right RDP",
            "SSH Workbench",
            "Langfuse Monitor",
            "Codex Agents",
            "STRIX OBSERVE",
            "Console resources",
            "Resources",
            "Repositories and Actions",
            "Engineering KPIs",
            "Dashboard navigation",
            "Isolated kiosk",
            "Deck controls",
        }
        result = dict(
            frames={name: rect for name, rect in result.items() if name in allowed},
            screen=[width, height],
            panels=[
                line
                for line in command("wmctrl", "-lG").splitlines()
                if line.endswith("xfce4-panel")
            ],
        )
    print(json.dumps(result, sort_keys=True))
