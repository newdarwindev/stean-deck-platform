"""Compare the X server's settled frame rectangles with the requested split."""

import re
import subprocess


def targets(width, height, x=0, y=0, *, upper=72, left=50, swap=False):
    # Keep both guests usable on the 1280x800 display. The second frame
    # receives the remaining pixels, including any odd column.
    minimum = min(600, width // 2)
    first = max(minimum, min(width - minimum, width * left // 100))
    top = height * upper // 100
    if upper != 72:
        top = min(max(510, top), height - 190) if height >= 700 else height * 72 // 100
    return {
        "Left RDP": (x + (width - first if swap else 0), y, first, top),
        "Right RDP": (x + (0 if swap else first), y, width - first, top),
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


def fit_custom(rows, wanted):
    """Apply the Lima tiler's border correction to an explicitly requested split."""
    for title, row in rows.items():
        wid = row[0]
        x, y, w, h = wanted[title]
        props = query("xprop", "-id", wid, "_NET_FRAME_EXTENTS", "WM_NORMAL_HINTS")
        ext = re.search(r"EXTENTS\(CARDINAL\) = (\d+), (\d+), (\d+), (\d+)", props)
        if not ext:
            continue
        if title == "SSH Workbench" and "resize increment" in props:
            query("xprop", "-id", wid, "-remove", "WM_NORMAL_HINTS")
        l, r, t, b = map(int, ext.groups())
        query(
            "wmctrl",
            "-ir",
            wid,
            "-e",
            f"0,{x},{y},{max(1, w - l - r)},{max(1, h - t - b)}",
        )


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
