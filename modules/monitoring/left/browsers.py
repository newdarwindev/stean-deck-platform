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
from browser import BOARD, CONFIG, home_page
from layout import place, workarea
from native_ui import geometry, package, make_pane, write_hub

STATE = Path.home() / ".local/state/stean"
STRIP = 40
OVERVIEW = "https://localhost:8444/deck/overview.html"


def rectangles(w, h):
    return geometry(w, h, package().pane_geometries)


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
        self.prefix = runtime()
        self.urls = json.loads((CONFIG / "browser.json").read_text())
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_hub(STATE, self.urls, BOARD, OVERVIEW)
        home_page(self.urls)
        self.mode = "home"
        self.targets = destinations(self.mode, self.urls)
        self.panes = [
            make_pane(
                CONFIG,
                name,
                url,
                self.prefix.parent,
                self.urls,
                self.conn,
                self.targets[0],
            )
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
        self.window.set_focus_on_map(False)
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
            pane.change(uri)

    def tick(self):
        from Xlib.error import XError

        now = time.monotonic()
        try:
            atom = self.conn.intern_atom("_STEAN_VIEW")
            nav = self.conn.create_resource_object("window", int(self.nav, 0))
            message = nav.get_full_property(atom, 0)
            if message is not None:
                nav.delete_property(atom)
                self.conn.flush()
                if message.format == 8 and message.value in (
                    b"home",
                    b"portal",
                    b"native",
                    b"traces",
                    b"sessions",
                    b"board",
                    b"activity",
                    b"report",
                ):
                    self.switch(message.value.decode("ascii"))
            command = self.prefix.with_suffix(".request")
            if command.is_file():
                raw = command.read_text()
                command.unlink(missing_ok=True)
                self.switch(*json.loads(raw))
            if any(pane.window and pane.window.home_pressed() for pane in self.panes):
                self.switch("home")
            for pane in self.panes:
                seed = (CONFIG / (pane.name + ".cookies")).stat().st_mtime_ns
                if self.cookies.get(pane.name, seed) != seed:
                    pane.close()
                    pane.last_attempt = 0
                self.cookies[pane.name] = seed
                pane.supervise(now)
            ids = [pane.xid for pane in self.panes]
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
            pane.script.unlink(missing_ok=True)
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
        try:
            from gi.repository import GLibUnix

            watch = GLibUnix.signal_add
        except ImportError:  # GLib versions before the separate Unix typelib
            watch = GLib.unix_signal_add
        watch(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
        try:
            Gtk.main()
        finally:
            manager.close()


if __name__ == "__main__":
    main()
