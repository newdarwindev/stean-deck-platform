"""The Viewer accepts button edges only. L/R select focus like Alt+Left/Right."""

import os
import re
import subprocess
from pathlib import Path
import hashlib
import json
import time

from tones import ACCENT
import previews
from viewer_api import WINDOW, query, select

CODES = "ABXYURDLZS"  # directions and Start use one ASCII byte on the wire
SHOULDERS = {"[": "left", "]": "right"}


def internal_screenshot():
    """Use the private Viewer capture flow; keep the host Steam button unmapped."""
    env = os.environ.copy()
    env.update(
        DISPLAY=":0",
        XAUTHORITY=str(Path.home() / ".Xauthority"),
        XDG_RUNTIME_DIR=f"/run/user/{os.getuid()}",
    )
    subprocess.Popen(
        [
            "/usr/bin/python3",
            "-B",
            "/opt/stean/modules/desktop/viewer/capture.py",
            "screen",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    )


def active():
    title = query("xdotool", "getactivewindow", "getwindowname").strip()
    if title != "SSH Workbench":
        return None
    fields = query(
        "tmux",
        "-N",
        "display",
        "-pt",
        WINDOW,
        "#{pane_id} #{@remote_target} #{@remote_retry} #{pane_dead} #{pane_in_mode} #{window_active} #{session_attached}",
    ).split()
    if (
        len(fields) == 7
        and re.fullmatch(r"%\d+", fields[0])
        and fields[1] in SHOULDERS.values()
        and fields[2:6] == ["0", "0", "0", "1"]
        and int(fields[6]) > 0
    ):
        return fields[0], fields[1]
    return None


def press(button, preview):
    if button == "P":
        preview.clear()
        internal_screenshot()
        return
    if button in SHOULDERS:
        wid = query(
            "xdotool", "search", "--onlyvisible", "--name", "^SSH Workbench$"
        ).splitlines()
        if len(wid) != 1:
            return
        query("xdotool", "windowactivate", "--sync", wid[0])
        select("pane-" + SHOULDERS[button])
        button = "S"
    if button not in CODES or len(button) != 1:
        return
    focus = active()
    if focus is None:
        preview.clear()
        return
    pane, role = focus
    # Only button edges enter the current keyboard path. Never carry a prompt,
    # shell text or a remote destination over the controller connection.
    reset = preview.update(button, role, time.monotonic(), pane)
    keys = ("S" if reset and button != "S" else "") + button
    raw = "".join("\033[85;" + str(910 + CODES.index(code)) + "~" for code in keys)
    query(
        "tmux",
        "-N",
        "if-shell",
        "-Ft",
        WINDOW,
        "#{==:#{pane_id}," + pane + "}",
        "send-keys -t "
        + pane
        + " -H "
        + " ".join(f"{b:02x}" for b in raw.encode("ascii")),
    )


class Index:
    def __init__(self, data):
        self.data = data
        self.clear()

    def clear(self):
        self.path = ""
        self.role = self.owner = None
        self.expires = 0

    def current(self, now):
        """A preview belongs to one exact Workbench pane, even after a swap."""
        if self.owner is None or now >= self.expires:
            return False
        try:
            return active() == self.owner
        except (ValueError, OSError, subprocess.SubprocessError):
            return False

    def update(self, button, role, now, pane=None):
        owner = (pane, role)
        reset = owner != self.owner or now >= self.expires or button == "S"
        self.owner = owner
        seq = "" if reset else self.path
        if button != "S":
            seq += "ABXY↑→↓←Z"[CODES.index(button)]
        self.role = role
        page = self.data["pages"].get(seq, 1)
        complete = seq in self.data["bindings"]
        self.path = "" if complete or page == 1 else seq
        self.expires = now + (1.8 if complete else 8)
        self.show(page, role)
        return reset


def run():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "monitoring"))
    from session_capabilities import prepare_gtk

    prepare_gtk()
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Poppler", "0.18")
    gi.require_foreign("cairo")
    from gi.repository import GLib, Gtk, Gdk, GdkPixbuf, Poppler

    class Preview(Index):
        def __init__(self):
            self.timer = 0
            self.window = Gtk.Window(type=Gtk.WindowType.POPUP)
            self.window.set_title("Stean Deck · Controller")
            self.window.set_accept_focus(False)
            self.window.set_focus_on_map(False)
            self.window.set_keep_above(True)
            self.window.connect("draw", self.draw)
            self.page = None
            folder = Path("/opt/stean/guide")
            pdf = folder / "stean-controller.pdf"
            data = json.loads((folder / "fixtures.json").read_bytes())
            if hashlib.sha256(pdf.read_bytes()).hexdigest() != data["pdfSHA256"]:
                raise ValueError("The controller index and PDF do not match")
            self.book = Poppler.Document.new_from_file(pdf.as_uri(), None)
            self.boxes = previews.slide_boxes(data)
            self.paths = previews.catalog(data)
            super().__init__(data)

        def draw(self, window, ctx):
            if self.page is None:
                return False
            width, height = window.get_size()
            w, h = self.page.get_size()
            ctx.scale(width / w, height / h)
            self.page.render(ctx)
            for pixbuf, (x, y, w, h) in self.images:
                ctx.save()
                ctx.rectangle(x, y, w, h)
                ctx.clip()
                ctx.set_source_rgb(11 / 255, 19 / 255, 37 / 255)
                ctx.paint()
                Gdk.cairo_set_source_pixbuf(
                    ctx,
                    pixbuf,
                    x + (w - pixbuf.get_width()) / 2,
                    y + (h - pixbuf.get_height()) / 2,
                )
                ctx.paint()
                ctx.restore()
            ctx.set_source_rgb(*(v / 255 for v in bytes.fromhex(ACCENT[self.role][1:])))
            ctx.set_line_width(3)
            ctx.rectangle(925, 445 if self.role == "left" else 503, 297, 50)
            ctx.stroke()
            return True

        def clear(self):
            super().clear()
            self.images = []
            self.window.hide()
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0

        def show(self, page, role):
            self.page = self.book.get_page(page - 1)
            self.images = []
            for file, box in previews.visible(self.paths, self.boxes[page]):
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        str(file), int(box[2]), int(box[3]), True
                    )
                except (GLib.Error, OSError):
                    continue  # A single damaged preview cannot block a selection.
                self.images.append((pixbuf, box))
            # Stay above the Workbench, never hiding its prompt or focus bar.
            display = Gdk.Display.get_default()
            screen = display.get_primary_monitor() or display.get_monitor(0)
            geo = screen.get_geometry()
            available = geo.height * 72 // 100
            try:
                line = next(
                    row
                    for row in query("wmctrl", "-lG").splitlines()
                    if row.endswith(" SSH Workbench")
                )
                available = max(280, int(line.split()[3]) - geo.y)
            except (
                ValueError,
                IndexError,
                StopIteration,
                OSError,
                subprocess.SubprocessError,
            ):
                pass
            height = min(available - 16, (geo.width - 16) * 9 // 16)
            width = height * 16 // 9
            self.window.resize(width, height)
            self.window.move(
                geo.x + (geo.width - width) // 2,
                geo.y + max(0, (available - height) // 2),
            )
            self.window.realize()
            surface = self.window.get_window()
            surface.set_pass_through(True)
            self.window.show_all()
            surface.raise_()
            self.window.queue_draw()
            if not self.timer:
                self.timer = GLib.timeout_add(125, self.guard)

        def guard(self):
            # The popup never receives keyboard focus itself. Observe its
            # owner while visible, including focus changes between key presses.
            if self.current(time.monotonic()):
                return True
            self.timer = 0
            self.clear()
            return False

    preview = Preview()

    def read(fd, condition):
        data = os.read(0, 32)
        if not data:
            Gtk.main_quit()
            return False
        for byte in data:
            try:
                press(chr(byte), preview)
            except (ValueError, OSError, subprocess.SubprocessError):
                preview.clear()
        return True

    GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, read)
    Gtk.main()


if __name__ == "__main__":
    os.environ.update(DISPLAY=":0", XAUTHORITY=os.path.expanduser("~/.Xauthority"))
    run()
