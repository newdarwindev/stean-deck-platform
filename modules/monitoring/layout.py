"""Place the complete Xfce frames in guest-local display coordinates."""

import argparse
import re
import subprocess
import time


def command(*args):
    return subprocess.check_output(
        args, text=True, stderr=subprocess.DEVNULL, timeout=3
    )


def target_frames(role, area):
    x, y, width, height = area
    if role == "right":
        reserve = min(height // 12, 68)
        lower = (height - reserve - 24) * 35 // 100
        upper = height - lower - 24
        return {
            "STRIX OBSERVE": (x + 12, y, width - 24, upper),
            "Codex Agents": (x + 12, y + upper + 12, width - 24, lower),
        }
    lower = min(224, (height * 22 + 50) // 100)
    agent_y = height - lower - 24
    return {
        "Langfuse Monitor": (
            x + 8,
            y + 8,
            min(width - 16, width * 76 // 100),
            agent_y - 16,
        ),
        "Codex Agents": (x + 24, y + agent_y, width - 48, lower),
    }


def display_area():
    geometry = command("xrandr", "--listmonitors").splitlines()[1:]
    monitor = next((row for row in geometry if "+*" in row), geometry[0])
    width, height, x, y = map(
        int, re.search(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)", monitor).groups()
    )
    return x, y, width, height


def windows():
    return {
        title: ident
        for line in command("wmctrl", "-l").splitlines()
        for parts in [line.split(maxsplit=3)]
        if len(parts) == 4
        for ident, _, _, title in [parts]
    }


def extents(window):
    value = command("xprop", "-id", window, "_NET_FRAME_EXTENTS")
    match = re.search(r"=\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", value)
    return tuple(map(int, match.groups())) if match else None


def fit(window, outer, terminal=False):
    decoration = extents(window)
    if decoration is None:
        return False
    left, right, top, bottom = decoration
    x, y, width, height = outer
    if width <= left + right or height <= top + bottom:
        return False
    if terminal:
        hints = command("xprop", "-id", window, "WM_NORMAL_HINTS")
        if "resize increment" in hints:
            command("xprop", "-id", window, "-remove", "WM_NORMAL_HINTS")
            time.sleep(0.12)
    command(
        "wmctrl",
        "-ir",
        window,
        "-e",
        f"1,{x},{y},{width - left - right},{height - top - bottom}",
    )
    return True


def actual_frame(window):
    decoration = extents(window)
    if decoration is None:
        return None
    left, right, top, bottom = decoration
    info = command("xwininfo", "-id", window)
    x, y, width, height = (
        int(re.search(r"^\s*" + field + r":\s+(-?\d+)", info, re.M)[1])
        for field in (
            "Absolute upper-left X",
            "Absolute upper-left Y",
            "Width",
            "Height",
        )
    )
    return x - left, y - top, width + left + right, height + top + bottom


def monitor(role):
    placed = {}
    while True:
        try:
            frames = target_frames(role, display_area())
            ids = windows()
            for title, frame in frames.items():
                window = ids.get(title)
                if window and placed.get(title) != (window, frame):
                    if fit(window, frame, terminal=title != "Langfuse Monitor"):
                        time.sleep(0.12)
                        if actual_frame(window) == frame:
                            placed[title] = window, frame
        except (
            OSError,
            ValueError,
            AttributeError,
            IndexError,
            subprocess.SubprocessError,
        ):
            pass
        time.sleep(0.7)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("left", "right"))
    monitor(parser.parse_args().role)
