"""Compare the X server's settled frame rectangles with the requested split."""

import re
import subprocess


def targets(width, height, x=0, y=0):
    half, top = width // 2, height * 72 // 100
    return {
        "Left RDP": (x, y, half, top),
        "Right RDP": (x + half, y, width - half, top),
        "SSH Workbench": (x, y + top, width, height - top),
    }


def query(*args):
    return subprocess.check_output(
        args, stderr=subprocess.DEVNULL, timeout=3, text=True
    )


def frame(wid):
    data = query("xwininfo", "-id", wid)
    ext = query("xprop", "-id", wid, "_NET_FRAME_EXTENTS").partition("=")[2]
    if not ext:
        return None
    left, right, top, bottom = map(int, ext.split(","))
    names = ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")
    coords = [re.search(field + r":\s+(-?\d+)", data) for field in names]
    if not all(coords):
        return None
    x, y, w, h = (int(m[1]) for m in coords)
    return x - left, y - top, w + left + right, h + top + bottom


class TileGuard:
    """Only remember verified geometry. Xfwm can ignore requests during a drag."""

    def __init__(self):
        self.valid = self.pending = None
        self.retry_at = 0
        self.interval = 1

    def check(self, rows, wanted, now, tile):
        layout = (rows, wanted)
        if layout == self.valid:
            return
        if self.pending != layout:
            self.pending = layout
            self.interval = 1
        elif now < self.retry_at:
            return
        if all(frame(row[0]) == wanted[title] for title, row in rows.items()):
            self.valid = layout
            self.pending = None
            return
        self.valid = None
        self.retry_at = now + self.interval
        self.interval = min(8, self.interval * 2)
        tile()
