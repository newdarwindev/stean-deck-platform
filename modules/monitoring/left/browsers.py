"""One pair of supervised surf processes for local reports and native Langfuse."""

import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browser import BOARD, CONFIG, Pane, home_page
from layout import place, workarea
from pages import home

STATE = Path.home() / ".local/state/stean"
STRIP = 40
OVERVIEW = "https://localhost:8444/deck/overview.html"


def rectangles(w, h):
    if w < 1000:
        split = h * 55 // 100
        return [(0, 0, w, split), (0, split, w, h - split)]
    split = w * 55 // 100
    return [(0, 0, split, h), (split, 0, w - split, h)]


def runtime():
    return Path(os.environ["XDG_RUNTIME_DIR"]) / (
        "stean-surf-" + os.environ["DISPLAY"].replace("/", "_")
    )


def request(mode, url=None):
    path = runtime()
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps([mode, url]))
    tmp.replace(path.with_suffix(".request"))
    subprocess.run(["wmctrl", "-s", "2"], check=True)


def open_managed(button, pane):
    request("report" if pane == "health" else "trace", button.get_uri())
    return True


def destinations(mode, urls, trace=None):
    landing = (STATE / "home.html").as_uri()
    report = (STATE / "report.html").as_uri()
    if mode == "trace":
        target = urlsplit(trace)
        if (
            target.scheme != "https"
            or target.netloc != "localhost:8443"
            or not target.path.startswith("/project/")
            or "/traces/" not in target.path
        ):
            raise ValueError("Invalid trace location")
        return trace, None
    return {
        "home": (landing, report),
        "portal": ((CONFIG / "desktop-home.html").as_uri(), None),
        "native": (urls["diagnostics"], urls["sessions"]),
        "traces": (urls["diagnostics"], None),
        "sessions": (None, urls["sessions"]),
        "board": (BOARD, None),
        "activity": (OVERVIEW, None),
        "report": (None, report),
    }[mode]


class Manager:
    def __init__(self):
        from Xlib import display
        from design import Gtk, button, style

        self.conn = display.Display()
        self.go = self.conn.intern_atom("_SURF_GO")
        self.utf8 = self.conn.intern_atom("UTF8_STRING")
        self.prefix = runtime()
        self.urls = json.loads((CONFIG / "browser.json").read_text())
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        (STATE / "home.html").write_text(
            home(
                [
                    (
                        "Conversations",
                        "Review sessions and their turns",
                        self.urls["sessions"],
                    ),
                    (
                        "Diagnostics",
                        "Inspect filtered telemetry",
                        self.urls["diagnostics"],
                    ),
                    ("Homarr", "Open Stean-status", BOARD),
                    ("Tokscale", "Usage by device and recent activity", OVERVIEW),
                    (
                        "Cluster health",
                        "Volumes, queues and workloads",
                        (STATE / "report.html").as_uri(),
                    ),
                ]
            )
        )
        home_page(self.urls)
        self.mode = "home"
        self.targets = destinations(self.mode, self.urls)
        self.panes = [
            Pane(name, url, self.prefix.parent)
            for name, url in zip(("diagnostics", "sessions"), self.targets)
        ]
        self.last = None
        self.window = Gtk.Window(title="Dashboard navigation")
        style(self.window, True)
        self.window.set_default_size(560, STRIP - 4)
        box = Gtk.Box(spacing=5, margin=4, homogeneous=True)
        self.window.add(box)
        self.buttons = {}
        for name, mode, hint in (
            ("‹ Monitor", "monitor", "Return to observations"),
            ("Home", "home", "Dashboard links and cluster report"),
            (
                "Split",
                "native",
                "Diagnostics and Conversations side by side or stacked",
            ),
            ("Traces", "traces", "Diagnostics traces"),
            ("Sessions", "sessions", "Conversations sessions"),
            ("Homarr", "board", "Open the Stean-status board"),
            ("Usage", "activity", "Tokscale device totals"),
            ("Cluster", "report", "Full cluster health"),
        ):
            widget = button(name, lambda _, m=mode: self.switch(m), hint)
            self.buttons[mode] = widget
            box.pack_start(widget, True, True, 0)
        self.window.connect("destroy", Gtk.main_quit)
        self.window.show_all()
        self.nav = hex(self.window.get_window().get_xid())
        self.highlight()
        self.cookies = {}

    def highlight(self):
        for mode, b in self.buttons.items():
            context = b.get_style_context()
            if mode == self.mode:
                context.add_class("selected")
            else:
                context.remove_class("selected")

    def switch(self, mode, trace=None):
        if mode == "monitor":
            subprocess.run(["wmctrl", "-s", "0"])
            return
        self.targets = destinations(mode, self.urls, trace)
        self.mode = mode
        self.highlight()
        self.last = None
        for pane, uri in zip(self.panes, self.targets):
            if uri is None:
                continue
            pane.url = uri
            if pane.window:
                window = self.conn.create_resource_object(
                    "window", int(pane.window, 16)
                )
                window.change_property(self.go, self.utf8, 8, uri.encode())
                self.conn.flush()
                pane.refresh = time.monotonic() + 30

    def tick(self):
        from Xlib.error import XError

        now = time.monotonic()
        try:
            command = self.prefix.with_suffix(".request")
            if command.is_file():
                raw = command.read_text()
                command.unlink(missing_ok=True)
                self.switch(*json.loads(raw))
            for pane in self.panes:
                seed = (CONFIG / (pane.name + ".cookies")).stat().st_mtime_ns
                if self.cookies.get(pane.name, seed) != seed:
                    pane.close()
                    pane.retry = now
                self.cookies[pane.name] = seed
                pane.supervise(now)
            ids = [pane.window for pane in self.panes]
            x, y, w, h = workarea()
            signature = (ids, x, y, w, h, self.mode)
            if signature == self.last:
                return True
            if not place(self.nav, (x, y), (2, 0, 0, w, STRIP)):
                return True
            frames = (
                rectangles(w, h - STRIP)
                if all(self.targets)
                else [(0, 0, w, h - STRIP)] * 2
            )
            for wid, frame, url in zip(ids, frames, self.targets):
                if not wid:
                    continue
                dx, dy, width, height = frame
                if not place(wid, (x, y), (2, dx, dy + STRIP, width, height)):
                    return True
                if not url:
                    subprocess.run(["xdotool", "windowminimize", wid], timeout=3)
                else:
                    subprocess.run(["xdotool", "windowmap", wid], timeout=3)
            self.last = signature
            state = self.prefix.with_suffix(".json")
            tmp = state.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(dict(mode=self.mode, windows=ids, toolbar=self.nav))
            )
            tmp.replace(state)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError, XError):
            self.last = None
        return True

    def close(self):
        for pane in self.panes:
            pane.close()
            pane.cookie.unlink(missing_ok=True)
        self.prefix.with_suffix(".json").unlink(missing_ok=True)


def main():
    import gi

    gi.require_version("GdkX11", "3.0")
    from gi.repository import GdkX11, GLib  # noqa: F401
    from design import Gtk

    os.umask(0o077)
    with runtime().with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manager = Manager()
        GLib.timeout_add(750, manager.tick)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
        try:
            Gtk.main()
        finally:
            manager.close()


if __name__ == "__main__":
    main()
