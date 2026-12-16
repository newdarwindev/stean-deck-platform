"""Capture a settled fixture window on a switch, never the desktop or keyboard."""

import json
from pathlib import Path
import select
import sys
import time

import capture
import previews

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "telemetry"))
from mock_speech import FOLDER, send

PANEL_TITLES = {
    "Console resources": "dash-resources",
    "Resources": "dash-resources",
    "Repositories and Actions": "dash-repos",
    "Engineering KPIs": "dash-kpi",
    "Deck controls": "dash-controls",
    "Isolated kiosk": "dash-kiosk",
}


def encode(pixels, Pixbuf):
    width, height = pixels.get_width(), pixels.get_height()
    if min(width, height) < 100:
        raise ValueError("Not a visible fixture")
    sample = pixels.scale_simple(24, 16, Pixbuf.InterpType.BILINEAR)
    if len(set(bytes(sample.get_pixels()))) < 10:
        raise ValueError("Blank fixture")
    k = min(1, 1024 / width, 800 / height)
    if k < 1:
        pixels = pixels.scale_simple(
            int(width * k), int(height * k), Pixbuf.InterpType.BILINEAR
        )
    # Terminals and a number of GTK clients use a 32-bit ARGB visual.
    # Glycin refuses to encode a JPEG from RGBA, even for fully opaque pixels.
    if pixels.get_has_alpha():
        w, h = pixels.get_width(), pixels.get_height()
        rgb = Pixbuf.Pixbuf.new(Pixbuf.Colorspace.RGB, False, 8, w, h)
        rgb.fill(0x0B1325FF)
        pixels.composite(
            rgb, 0, 0, w, h, 0.0, 0.0, 1.0, 1.0, Pixbuf.InterpType.NEAREST, 255
        )
        pixels = rgb
    for quality in ("89", "78", "60"):
        raw = pixels.save_to_bufferv("jpeg", ["quality"], [quality])[1]
        if len(raw) <= previews.MAX_SIZE:
            return previews.image_bytes(raw)
    raise ValueError("Preview too large")


def launch():
    from Xlib import display, X, error

    _, Gdk, GLib, Pixbuf = capture.gtk()
    from gi.repository import GdkX11

    # Wait on EWMH properties, not a polling loop or a stream of screenshots.
    x = display.Display()
    root = x.screen().root
    active = x.intern_atom("_NET_ACTIVE_WINDOW")
    app = x.intern_atom("_STEAN_LAUNCH")
    name = x.intern_atom("_NET_WM_NAME")
    keys = {}
    revision = None
    root.change_attributes(event_mask=X.PropertyChangeMask)
    window = None

    def current():
        data = root.get_full_property(active, X.AnyPropertyType)
        if data and len(data.value) and data.value[0]:
            return x.create_resource_object("window", data.value[0])

    def identity(w):
        def prop(key):
            val = w.get_property(key, X.AnyPropertyType, 0, 128)
            return (
                val.value.decode("utf-8", "replace") if val and val.format == 8 else ""
            )

        tag = prop(app)
        if not tag and not (w.get_wm_class() or ("",))[0] in (
            "controls.py",
            "workspaces.py",
            "xfreerdp",
            "xfreerdp3",
        ):
            return None
        title = prop(name)
        if not tag:
            tag = PANEL_TITLES.get(title, "")
        # The controller may publish a new map while an Xfce session is alive.
        # Re-read on a recognized switch only, keeping the old map on failure.
        nonlocal keys, revision
        try:
            meta = previews.GUIDE.stat()
            stamp = meta.st_ino, meta.st_mtime_ns
            if revision != stamp:
                keys = previews.lookup(json.loads(previews.GUIDE.read_bytes()))
                revision = stamp
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return previews.resolve(keys, tag, title)

    def photograph(w, key):
        if w != current() or identity(w) != key:
            return
        d = Gdk.Display.get_default()
        d.error_trap_push()
        try:
            handle = GdkX11.X11Window.foreign_new_for_display(d, w.id)
            raw = encode(capture.snapshot(Gdk, handle), Pixbuf)
        finally:
            d.flush()
            d.error_trap_pop_ignored()
        if w != current() or identity(w) != key:
            return
        tag = previews.enqueue(previews.SPOOL, raw)
        if not send(FOLDER, json.dumps({"preview": key, "tag": tag}).encode() + b"\n"):
            return False
        return True

    last = None
    due = None
    attempts = 0
    while True:
        try:
            focused = current()
            if window != focused:
                if window:
                    window.change_attributes(event_mask=0, onerror=lambda *_: True)
                window = focused
                if window:
                    window.change_attributes(
                        event_mask=X.PropertyChangeMask, onerror=lambda *_: True
                    )
            key = identity(window) if window else None
            pair = (window, key)
            if pair != last:
                last = pair
                attempts = 0
                due = (
                    (
                        time.monotonic()
                        + (1.7 if key.startswith(("spindle/", "mlabs/")) else 0.82)
                    )
                    if key
                    else None
                )
            if due and time.monotonic() >= due:
                due = None
                try:
                    sent = photograph(window, key)
                except (OSError, ValueError, GLib.Error):
                    sent = False
                if sent is False and attempts < 2:
                    attempts += 1
                    due = time.monotonic() + attempts
        except error.BadWindow:
            due = None
            window = None
        # Ignore all other events, especially the clock, focus borders and title
        # updates of unrelated windows. A relaunch gets its own window ID.
        x.flush()
        while True:
            timeout = None if not due else max(0, due - time.monotonic())
            if (
                not x.pending_events()
                and not select.select([x.fileno()], [], [], timeout)[0]
            ):
                break
            ev = x.next_event()
            if ev.type == X.PropertyNotify and ev.atom in (active, app, name):
                break


if __name__ == "__main__":
    launch()
