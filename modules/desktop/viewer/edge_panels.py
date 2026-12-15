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


def triggers(lines, width, height):
    # A 3px pointer target can stay at the previous resolution even when the
    # real autohiding dock is correctly hidden. Match only our horizontal docks.
    panels = []
    for line in lines:
        p = line.split(None, 7)
        if len(p) == 8 and p[1] == "-1" and p[7] == "xfce4-panel":
            panels.append((p[0], *map(int, p[2:6])))
    for wid, x, y, w, h in panels:
        if h != 3:
            continue
        if (
            y == x == 0
            and w != width
            and any(
                px == 0 and py <= 0 and pw == width and ph >= 16
                for _, px, py, pw, ph in panels
            )
        ):
            yield ("windowsize", wid, str(width), str(h))
        if (
            y > 4
            and y + h != height
            and any(
                px == x and py > 4 and pw == w and ph >= 16
                for _, px, py, pw, ph in panels
            )
        ):
            yield ("windowmove", wid, str(x), str(height - h))


class PanelGuard:
    def __init__(self):
        self.last = None
        self.next_check = 0
        self.height = None
        self.triggers = set()

    def check(self, lines, height, width=None):
        now = time.monotonic()
        if height != self.height:
            self.next_check = 0
            self.height = height
        if width:
            pending = set(triggers(lines, width, height))
            for change in pending & self.triggers:
                try:
                    subprocess.run(
                        ["xdotool", *change], check=True, timeout=2, capture_output=True
                    )
                except (OSError, subprocess.SubprocessError):
                    pass
            self.triggers = pending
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
