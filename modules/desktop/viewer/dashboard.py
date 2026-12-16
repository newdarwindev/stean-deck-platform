"""Re-tile after a geometry change and restore only missing dashboard windows."""

import os
from pathlib import Path
import runpy
import subprocess
import time

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "monitoring"))
from session_capabilities import prepare_gtk

prepare_gtk()

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, GLib, Gdk

from keyring_state import DIRECTORY
from edge_panels import PanelGuard
from viewer_tiles import TileGuard, fit_custom
from viewer_api import Layout
from focus_frames import Frames, HOSTS
from tones import ACCENT

LIMA = Path("/opt/stean/packaged/lima-remote-desktop")
MESSAGES = runpy.run_path(str(LIMA / "dashboard-status.py"))["MESSAGES"]
CLIENTS = {
    "Left RDP": "stean-rdp@left.service",
    "Right RDP": "stean-rdp@right.service",
    "SSH Workbench": "stean-terminal.service",
}


def query(*args):
    return subprocess.check_output(
        args, stderr=subprocess.DEVNULL, text=True, timeout=3
    )


def control(action, *units):
    subprocess.run(
        ["systemctl", "--user", "--no-block", action, *units], timeout=4, check=True
    )


class Dashboard:
    def __init__(self):
        self.panels = PanelGuard()
        self.frames = Frames(GLib)
        self.tiles = TileGuard()
        self.layout = Layout()
        self.missing = {}
        self.placeholders = {}
        self.failures = 0
        self.focused = False
        self.last_start = 0
        self.tick()
        GLib.timeout_add(950, self.tick)

    def placeholder(self, title, index, rect):
        if title not in self.placeholders:
            window = Gtk.Window(title="Waiting · " + title)
            window.set_decorated(False)
            window.set_accept_focus(False)
            window.set_skip_taskbar_hint(True)
            window.set_keep_below(True)
            text = Gtk.Label()
            text.set_justify(Gtk.Justification.CENTER)
            window.add(text)
            self.placeholders[title] = window, text
        window, text = self.placeholders[title]
        info = "Restoring shared tmux session"
        if index != 2:
            try:
                info = (
                    DIRECTORY / ("left.state" if index == 0 else "right.state")
                ).read_text()
            except OSError:
                info = "Waiting for the private desktop"
            if info in MESSAGES:
                info = "\n".join(MESSAGES[info])
        accent = ACCENT[HOSTS.get(title, "viewer")]
        text.set_markup(
            f'<span color="{accent}" weight="bold" size="large">{title}</span>'
            f'\n\n<span color="#b5c5d7">{GLib.markup_escape_text(info)}</span>'
        )
        x, y, w, h = rect
        window.resize(w, h)
        window.move(x, y)
        window.show_all()

    def refresh(self):
        now = time.monotonic()
        width, height = map(int, query("xdotool", "getdisplaygeometry").split())
        rows = {}
        windows = query("wmctrl", "-lG").splitlines()
        self.panels.check(windows, height, width)
        for line in windows:
            row = line.split(None, 7)
            if len(row) == 8 and row[7] in CLIENTS:
                rows[row[7]] = tuple(row[:6])
        try:
            self.layout.poll(rows, width, height)
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            # Malformed or interrupted local requests must never stop recovery.
            pass
        wanted = self.layout.rectangles(width, height)
        if now - self.last_start >= 15:
            # "start" on an active unit is idempotent, including during a retry.
            control(
                "start",
                "stean-workbench.service",
                "stean-tunnel.service",
                *CLIENTS.values(),
            )
            self.last_start = now
        for index, (title, unit) in enumerate(CLIENTS.items()):
            if title in rows:
                if title in self.placeholders:
                    self.placeholders.pop(title)[0].destroy()
                self.missing.pop(title, None)
                continue
            since = self.missing.setdefault(title, now)
            if now - since >= 4:
                self.placeholder(title, index, wanted[title])
            # A client stuck before mapping its window can be alive forever.
            if now - since >= 55:
                control("restart", unit)
                self.missing[title] = now

        def tile():
            if not self.layout.standard:
                return fit_custom(rows, wanted)
            subprocess.run(
                ["bash", str(LIMA / "rdp-dashboard-tile.sh")], check=True, timeout=6
            )

        self.tiles.check(rows, wanted, now, tile)
        self.frames.sync(rows)
        if not self.focused and set(rows) == CLIENTS.keys():
            subprocess.run(["wmctrl", "-ia", rows["SSH Workbench"][0]], timeout=4)
            self.focused = True

    def tick(self):
        try:
            self.refresh()
            self.failures = 0
        except (ValueError, OSError, subprocess.SubprocessError):
            self.failures += 1
            if self.failures >= 5:
                Gtk.main_quit()
                return False
        return True


if __name__ == "__main__":
    os.umask(0o077)
    style = Gtk.CssProvider()
    style.load_from_data(b"window { background: #0d1625; font: 11pt 'DejaVu Sans'; }")
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 600)
    dashboard = Dashboard()
    Gtk.main()
