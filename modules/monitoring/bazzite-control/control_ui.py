"""GTK4 touchscreen control center for the physical Deck."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk

import panel


CSS = b"""
window { background: #101924; color: #eff7ff; }
.main { padding: 20px 24px 16px; }
.eyebrow { color: #70ddd1; font-weight: bold; font-size: 11px; letter-spacing: 2px; }
.title { font-weight: bold; font-size: 29px; }
.muted { color: #adbed1; font-size: 13px; }
.card { background: #1c2b3d; border-radius: 12px; padding: 10px 13px; }
.row-title { font-size: 17px; font-weight: bold; }
.value { color: #7ef0df; font-size: 19px; font-weight: bold; }
button { min-height: 34px; min-width: 46px; padding: 4px 11px;
         background: #2b4057; border: 1px solid #4b6278; color: #eff7ff; }
button:hover { background: #385873; }
button:disabled { background: #1e3042; color: #8299ae; border-color: #35495c; }
button:focus-visible, scale:focus-visible { outline: 2px solid #70ddd1; }
scale { min-height: 38px; padding: 2px 10px; }
scale trough { min-height: 10px; background: #394b61; }
scale highlight { background: #46cabc; }
scale slider { min-width: 27px; min-height: 27px; background: #f1ffff; }
.status { color: #f8dc96; font-size: 13px; }
"""


def box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, style=None):
    widget = Gtk.Box(orientation=orientation, spacing=spacing)
    if style:
        widget.add_css_class(style)
    return widget


def label(text, style=None, expand=False):
    widget = Gtk.Label(label=text, xalign=0)
    if style:
        widget.add_css_class(style)
    widget.set_hexpand(expand)
    return widget


def helper(action, value=None):
    args = [sys.executable, str(Path(__file__).with_name("panel.py")), action]
    if value is not None:
        args.append(str(value))
    result = subprocess.run(args, capture_output=True, text=True, timeout=270)
    if result.returncode:
        raise RuntimeError(f"{action} did not complete ({result.returncode})")
    return json.loads(result.stdout) if action == "status" else result.stdout.strip()


class Controls(Gtk.Application):
    def __init__(self, run=helper):
        super().__init__(application_id="dev.newdarwin.SteanDeckControls")
        self.invoke = run
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.busy = False
        self.refreshing = False
        self.patch_sliders = False
        self.timers, self.pending, self.values, self.scales = {}, {}, {}, {}
        self.detail = {}
        self.buttons = []
        self.closing = False

    def do_activate(self):
        if self.get_active_window():
            self.get_active_window().present()
            return
        window = Gtk.ApplicationWindow(application=self, title="Stean Deck Control Center")
        window.set_default_size(650, 704)
        window.connect("close-request", self.close)
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(window.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        main = box(Gtk.Orientation.VERTICAL, 8, "main")
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(main)
        window.set_child(scroller)
        main.append(label("STEAN DECK   /   LOCAL CONTROLS", "eyebrow"))
        main.append(label("Control Center", "title"))
        main.append(label("Physical display, audio and remote connections", "muted"))
        self.card(main, "Display power", "screen", (("Screen toggle", "screen"),))
        self.slider(main, "Backlight", "brightness", (("Minimum", "min"), ("Regular", "normal")), 1)
        self.slider(main, "Output volume", "volume", (("−5", "vol-down"), ("Mute", "mute"), ("+5", "vol-up")), 0)
        self.card(main, "SSH", "ssh", (("Turn on", "ssh-on"), ("Turn off", "ssh-off")))
        self.card(main, "Remote Desktop", "rdp", (("Turn on", "rdp-on"), ("Turn off", "rdp-off")))
        footer = box()
        self.status = label("Reading current settings…", "status", True)
        self.status.set_wrap(True)
        footer.append(self.status)
        refresh = Gtk.Button(label="Refresh")
        refresh.connect("clicked", lambda *_: self.refresh())
        footer.append(refresh)
        main.append(footer)
        window.present()
        GLib.timeout_add(150, self.place, window)
        self.refresh()
        GLib.timeout_add_seconds(8, self.tick)

    def place(self, window):
        # GTK supports Wayland; GNOME does not let a native Wayland client
        # anchor itself. The installed Deck session deliberately selects GTK's
        # X11 backend for placement, retaining GTK events and accessibility.
        if "X11Display" not in window.get_display().__gtype__.name:
            return GLib.SOURCE_REMOVE
        import os
        try:
            ids = subprocess.run(
                ["/usr/bin/xdotool", "search", "--onlyvisible", "--all", "--pid",
                 str(os.getpid()), "--name", "^Stean Deck Control Center$"],
                capture_output=True, text=True, check=True, timeout=2).stdout.split()
            if len(ids) == 1:
                subprocess.run(["/usr/bin/wmctrl", "-ir", hex(int(ids[0])), "-e",
                                "0,8,40,-1,-1"], timeout=2)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return GLib.SOURCE_REMOVE

    def button(self, text, action):
        item = Gtk.Button(label=text, sensitive=False)
        item.connect("clicked", lambda *_: self.perform(action))
        self.buttons.append((item, action))
        return item

    def card(self, main, title, key, actions):
        card = box(Gtk.Orientation.VERTICAL, 3, "card")
        row = box()
        row.append(label(title, "row-title", True))
        self.values[key] = label("…", "value")
        row.append(self.values[key])
        card.append(row)
        row = box()
        self.detail[key] = label("Checking…", "muted", True)
        self.detail[key].set_wrap(True)
        row.append(self.detail[key])
        for text, action in actions:
            row.append(self.button(text, action))
        card.append(row)
        main.append(card)

    def slider(self, main, title, key, actions, minimum):
        card = box(Gtk.Orientation.VERTICAL, 2, "card")
        row = box()
        row.append(label(title, "row-title", True))
        self.values[key] = label("…", "value")
        row.append(self.values[key])
        card.append(row)
        row = box()
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, 100, 1)
        scale.set_hexpand(True)
        scale.set_sensitive(False)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [title])
        scale.connect("value-changed", self.changed, key)
        self.scales[key] = scale
        row.append(scale)
        for text, action in actions:
            row.append(self.button(text, action))
        card.append(row)
        main.append(card)

    def changed(self, scale, key):
        if self.patch_sliders:
            return
        value = round(scale.get_value())
        self.values[key].set_label(f"{value}%")
        self.pending[key] = value
        if key in self.timers:
            GLib.source_remove(self.timers.pop(key))
        self.timers[key] = GLib.timeout_add(145, self.dispatch, key)

    def dispatch(self, key):
        self.timers.pop(key, None)
        self.flush()
        return GLib.SOURCE_REMOVE

    def flush(self):
        if not self.busy:
            for key in tuple(self.pending):
                if key not in self.timers:
                    self.perform(key, self.pending.pop(key))
                    return True
        return False

    def submit(self, action, value, done):
        future = self.executor.submit(self.invoke, action, value)
        future.add_done_callback(lambda result: GLib.idle_add(done, result))

    def perform(self, action, value=None):
        if self.busy or self.closing:
            return
        self.busy = True
        for widget, _ in self.buttons:
            widget.set_sensitive(False)
        self.status.set_label("Applying setting…")
        self.submit(action, value, lambda result: self.finished(action, result))

    def finished(self, action, future):
        if self.closing:
            return GLib.SOURCE_REMOVE
        self.busy = False
        try:
            message = future.result() or "Done."
            self.status.set_label(message)
            print(f"Deck control [{action}]: {message}", flush=True)
        except Exception:
            self.status.set_label("Control did not complete. Check current settings.")
        if not self.flush():
            self.refresh()
        return GLib.SOURCE_REMOVE

    def tick(self):
        if self.closing:
            return GLib.SOURCE_REMOVE
        self.refresh()
        return GLib.SOURCE_CONTINUE

    def refresh(self):
        if self.busy or self.refreshing or self.closing:
            return
        self.refreshing = True
        self.submit("status", None, self.readback)

    def readback(self, future):
        self.refreshing = False
        if self.closing or self.busy:
            return GLib.SOURCE_REMOVE
        try:
            data = future.result()
        except Exception:
            self.status.set_label("Could not read the current settings.")
            for widget, _ in self.buttons:
                widget.set_sensitive(False)
            for scale in self.scales.values():
                scale.set_sensitive(False)
            return GLib.SOURCE_REMOVE
        self.patch_sliders = True
        try:
            for key, scale in self.scales.items():
                value = data.get(key)
                scale.set_sensitive(isinstance(value, int))
                if key not in self.pending:
                    if isinstance(value, int):
                        scale.set_value(value)
                    muted = " · muted" if key == "volume" and data.get("muted") == "yes" else ""
                    self.values[key].set_label(f"{value}%{muted}" if isinstance(value, int) else "Unavailable")
            for key in ("screen", "ssh", "rdp"):
                self.values[key].set_label(data[key])
            self.detail["screen"].set_label(data["binding"])
            for key, port in (("ssh", 22), ("rdp", data["rdp_port"])):
                peers = data[key + "_peers"]
                self.detail[key].set_label(f"Port {port or 'unknown'} · {peers if peers is not None else 'unknown'} active clients")
            for widget, action in self.buttons:
                name = action.partition("-")[0]
                if name in ("ssh", "rdp"):
                    desired = "On" if action.endswith("-on") else "Off"
                    ready = data[name] not in {desired, "Unavailable"}
                    if desired == "Off":
                        ready = ready and data[name + "_peers"] == 0
                else:
                    key = "screen" if action == "screen" else ("brightness" if action in {"min", "normal"} else "volume")
                    ready = data[key] not in {None, "Unavailable"}
                widget.set_sensitive(ready)
            if self.status.get_label() == "Reading current settings…":
                self.status.set_label("Ready · settings read from this Deck")
        finally:
            self.patch_sliders = False
        return GLib.SOURCE_REMOVE

    def close(self, *_):
        self.closing = True
        self.executor.shutdown(wait=False, cancel_futures=True)
        return False


if __name__ == "__main__":
    raise SystemExit(Controls().run(sys.argv))
