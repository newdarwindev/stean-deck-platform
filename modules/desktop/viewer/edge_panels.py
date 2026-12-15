"""Repair an Xfce dock left at its old hidden Y coordinate after RandR."""

import subprocess
import time


def misplaced(lines, height):
    for line in lines:
        parts = line.split(None, 7)
        if len(parts) != 8 or parts[1] != "-1" or parts[7] != "xfce4-panel":
            continue
        y, h = int(parts[3]), int(parts[5])
        if h >= 16 and 4 < y and y + h < height - 4:
            return parts[0], y, h, height


def reanchor():
    # Re-evaluate the built-in bottom panel's hidden position without
    # restarting Xfce, stealing focus or changing the reserved work area.
    args = ["xfconf-query", "-c", "xfce4-panel", "-p", "/panels/panel-2/"]

    def read(name):
        return subprocess.check_output(
            [*args[:-1], args[-1] + name], text=True, timeout=2
        ).strip()

    if not read("position").startswith("p=10;") or read("autohide-behavior") != "2":
        return
    prop = [*args[:-1], args[-1] + "autohide-behavior", "-s"]
    try:
        subprocess.run([*prop, "1"], check=True, timeout=2)
    finally:
        subprocess.run([*prop, "2"], check=True, timeout=2)


class PanelGuard:
    def __init__(self):
        self.last = None
        self.next_check = 0
        self.height = None

    def check(self, lines, height):
        now = time.monotonic()
        if height != self.height:
            self.next_check = 0
            self.height = height
        if now < self.next_check:
            return
        dock = misplaced(lines, height)
        if dock and self.last == dock:
            self.next_check = now + 12
            self.last = None
            try:
                reanchor()
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            self.last = dock
