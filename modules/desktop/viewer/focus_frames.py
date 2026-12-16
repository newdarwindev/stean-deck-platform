"""Paint the two existing Xfwm pixels per host, including a split Workbench.

A shaped child of the window manager's frame follows its parent through moves,
stacking, minimisation, workspace changes and destruction. Its input region is
empty. It cannot receive a click or obscure a panel or a dialog above the frame.
"""

import subprocess
import time

from tones import ACCENT, BORDER
from viewer_tiles import query

SHELL = "SSH Workbench"
HOSTS = {"Left RDP": "left", "Right RDP": "right"}
CHANGE = "_STEAN_WORKBENCH_LAYOUT"
CELL = "_STEAN_WORKBENCH_CELL"
WINDOW = "remote-ssh:Hosts"
FIELDS = "#{@remote_target} #{pane_active} #{window_zoomed_flag} #{pane_left} #{pane_width} #{window_width}"


def segments(width, rows, cell=0, inset=3):
    """Return horizontal intervals by actual pane location, independent of host order."""
    panes = []
    for line in rows.splitlines():
        fields = line.split()
        if len(fields) != 6 or fields[0] not in HOSTS.values():
            continue
        role = fields[0]
        selected, zoomed, left, n, total = map(int, fields[1:])
        if n <= 0 or total <= 0 or left < 0 or left + n > total:
            continue
        if zoomed:
            if selected:
                return [(0, width, role, True)]
            continue
        panes.append((left, role, bool(selected), n, total))
    panes.sort()
    if not panes:
        return []
    if len(panes) == 1:
        _, role, active, _, _ = panes[0]
        return [(0, width, role, active)]
    (start, a, active, n, total), (second, b, picked, m, other) = panes[:2]
    if start or n + 1 != second or second + m != total or other != total or a == b:
        return []
    # Centre the two adjacent frame edges on the single tmux separator.
    if not cell:
        cell = (width - 2 * inset) // total
    split = (
        inset + (2 * second - 1) * cell // 2
        if 0 < cell < 128 and total * cell + 2 * inset <= width
        else (2 * second - 1) * width // (2 * total)
    )
    if not 4 <= split <= width - 4:
        return []
    return [(0, split, a, active), (split, width - split, b, picked)]


def rings(title, width, focused, panes, cell=0, inset=3):
    pieces = (
        [(0, width, HOSTS[title], True)]
        if title in HOSTS
        else segments(width, panes, cell, inset)
    )
    return [
        (x, w, (ACCENT if selected and focused else BORDER)[role])
        for x, w, role, selected in pieces
    ]


def outline(width, height, first=True, last=True, footer=0):
    # The tmux status line spans both panes. Leave its text uninterrupted.
    side = height - 4
    inner = max(1, side - footer)
    return [
        (0, 0, width, 2),
        (0, 2, 2, side if first else inner),
        (width - 2, 2, 2, side if last else inner),
        (0, height - 2, width, 2),
    ]


def theme_command(role, selected):
    """Send only the focus bit to an already paired desktop."""
    if role not in HOSTS.values():
        raise ValueError("Unknown desktop")
    return [
        "ssh",
        "-qT",
        "-oBatchMode=yes",
        "-oConnectTimeout=3",
        "-oStrictHostKeyChecking=yes",
        "rdp-" + role,
        "python3 -B /opt/stean/modules/desktop/viewer/tones.py "
        + ("selected" if selected else "quiet"),
    ]


class GuestFocus:
    """Coalesce rapid changes. One short request at a time per guest, no input forwarding."""

    def __init__(self, glib):
        self.glib = glib
        self.want = {}
        self.sent = {}
        self.pending = {}
        self.next = {}
        self.checking = False

    def update(self, rows, active):
        for title, role in HOSTS.items():
            wid = int(rows[title][0], 16) if title in rows else None
            self.want[role] = (wid, active == wid)
        if not self.checking and self.tick():
            self.checking = True
            self.glib.timeout_add(60, self.tick)

    def tick(self):
        now = time.monotonic()
        for role, want in self.want.items():
            if role in self.pending:
                proc, last, start = self.pending[role]
                result = proc.poll()
                if result is None:
                    if now - start > 6:
                        proc.kill()
                    continue
                del self.pending[role]
                if result == 0:
                    self.sent[role] = last
                else:
                    self.sent.pop(role, None)
                    self.next[role] = now + 3
            if self.sent.get(role) == want or self.next.get(role, 0) > now:
                continue
            try:
                proc = subprocess.Popen(
                    theme_command(role, want[1]),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.pending[role] = proc, want, now
            except OSError:
                self.next[role] = now + 3
        self.checking = bool(self.pending)
        return self.checking


class Frames:
    def __init__(self, glib):
        from Xlib import display, X, error
        from Xlib.ext import shape

        self.X, self.shape = X, shape
        self.glib = glib
        self.display = display.Display()
        self.root = self.display.screen().root
        self.active = self.display.intern_atom("_NET_ACTIVE_WINDOW")
        self.changed = self.display.intern_atom(CHANGE)
        self.cell = self.display.intern_atom(CELL)
        self.frames = {}
        self.drawn = {}
        self.windows = {}
        self.panes = ""
        self.last_focus = None
        self.guests = GuestFocus(glib)
        self.pending = False
        self.errors = (error.BadWindow, error.BadDrawable, error.BadMatch)
        self.display.set_error_handler(self.error)
        self.root.change_attributes(event_mask=X.PropertyChangeMask)
        self.display.flush()
        glib.io_add_watch(
            self.display.fileno(), glib.PRIORITY_DEFAULT, glib.IO_IN, self.drain
        )

    def error(self, error, request):
        # The client can disappear between a geometry query and ClearArea.
        # Xfwm destroys its frame (and our child) in the same transaction.
        if not isinstance(error, self.errors):
            import sys

            print("Frame drawing:", type(error).__name__, file=sys.stderr)

    def drain(self, *_args):
        changed = False
        while self.display.pending_events():
            ev = self.display.next_event()
            if ev.type == self.X.PropertyNotify and ev.atom in (
                self.active,
                self.changed,
                self.cell,
            ):
                changed = True
            elif ev.type in (
                self.X.ConfigureNotify,
                self.X.DestroyNotify,
                self.X.ReparentNotify,
            ):
                changed = True
        if changed and not self.pending:
            self.pending = True
            self.glib.timeout_add(16, self.repaint)
        return True

    def repaint(self):
        self.pending = False
        self.sync(self.windows)
        return False

    def remove(self, title):
        for win in self.frames.pop(title, []):
            win.destroy()
        self.drawn.pop(title, None)

    def paint(self, title, wid, focused):
        x = self.X
        client = self.display.create_resource_object("window", wid)
        parent = client.query_tree().parent
        if parent.id == self.root.id:
            self.remove(title)
            return
        rect = parent.get_geometry()
        if rect.width < 8 or rect.height < 8 or rect.depth != 24:
            self.remove(title)
            return
        cell, inset, footer = 0, 3, 36
        if title == SHELL:
            prop = client.get_full_property(self.cell, x.AnyPropertyType)
            if (
                prop
                and prop.format == 32
                and len(prop.value) == 3
                and all(0 < int(v) < 128 for v in prop.value)
            ):
                cell, inset, footer = map(int, prop.value)
        pieces = rings(title, rect.width, focused, self.panes, cell, inset)
        key = wid, parent.id, rect.height, pieces, footer
        old = self.drawn.get(title)
        if old == key:
            return
        if old is None or old[:2] != key[:2]:
            self.remove(title)
            parent.change_attributes(event_mask=x.StructureNotifyMask)
            client.change_attributes(
                event_mask=x.StructureNotifyMask | x.PropertyChangeMask
            )
        children = self.frames.setdefault(title, [])
        for i, (left, width, color) in enumerate(pieces):
            pixel = int(color[1:], 16)
            if i >= len(children):
                win = parent.create_window(
                    left,
                    0,
                    width,
                    rect.height,
                    0,
                    x.CopyFromParent,
                    x.InputOutput,
                    x.CopyFromParent,
                    background_pixel=pixel,
                    override_redirect=True,
                )
                children.append(win)
                win.shape_rectangles(
                    self.shape.SO.Set, self.shape.SK.Input, x.Unsorted, 0, 0, []
                )
            else:
                win = children[i]
                win.change_attributes(background_pixel=pixel)
                win.configure(
                    x=left, width=width, height=rect.height, stack_mode=x.Above
                )
            win.shape_rectangles(
                self.shape.SO.Set,
                self.shape.SK.Bounding,
                x.Unsorted,
                0,
                0,
                outline(width, rect.height, i == 0, i == len(pieces) - 1, footer),
            )
            win.clear_area()
            win.map()
        while len(children) > len(pieces):
            children.pop().destroy()
        self.drawn[title] = key

    def sync(self, rows):
        self.windows = rows
        for title in self.frames.keys() - rows.keys():
            self.remove(title)
        prop = self.root.get_full_property(self.active, self.X.AnyPropertyType)
        active = int(prop.value[0]) if prop and len(prop.value) else 0
        self.guests.update(rows, active)
        if SHELL in rows:
            focused = active == int(rows[SHELL][0], 16)
            try:
                self.panes = query(
                    "tmux", "-N", "list-panes", "-t", WINDOW, "-F", FIELDS
                )
                if self.last_focus != focused:
                    query(
                        "tmux",
                        "-N",
                        "set",
                        "-w",
                        "-t",
                        WINDOW,
                        "@stean_focused",
                        str(int(focused)),
                    )
                    self.last_focus = focused
            except (OSError, subprocess.SubprocessError):
                self.last_focus = None
                self.panes = ""
        for title, row in rows.items():
            try:
                wid = int(row[0], 16)
                self.paint(title, wid, active == wid)
            except self.errors:
                self.remove(title)
        self.display.flush()
        self.drain()
