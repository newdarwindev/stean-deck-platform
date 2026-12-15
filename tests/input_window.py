"""Ephemeral, non-recording receiver for the explicit viewer input check."""

import json
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

title = "Stean input " + sys.argv[1]
w = Gtk.Window(title=title)
w.set_keep_above(True)
w.set_decorated(False)
w.set_default_size(252, 104)
w.set_focus_on_map(False)
area = w.get_display().get_monitor(0).get_geometry()
x, y = area.width // 2, int(area.height * float(sys.argv[2]))
w.move(x - 126, y - 52)
w.add_events(Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.SCROLL_MASK)
label = Gtk.Label(label="Stean  ·  checking pointer")
label.set_can_focus(True)
w.add(label)
w.set_focus(label)
result = {}


def pointer(_w, event):
    if event.button == 1 and abs(event.x_root - x) < 24 and abs(event.y_root - y) < 24:
        result["click"] = [round(event.x_root), round(event.y_root)]
        w.set_title(title + " clicked")
        label.set_text("Stean  ·  checking scroll")
    return True


def scroll(_w, event):
    if "click" in result and (
        event.direction == Gdk.ScrollDirection.UP
        or (event.direction == Gdk.ScrollDirection.SMOOTH and event.delta_y < 0)
    ):
        result["wheel"] = True
        w.set_title(title + " scrolled")
        label.set_text("Stean  ·  checking keyboard")
    return True


def key(_w, event):
    # Do not capture or log any text. Only the requested arrow key counts.
    if result.get("wheel") and event.keyval == Gdk.KEY_Left:
        if event.type == Gdk.EventType.KEY_PRESS:
            result["pressed"] = True
        if event.type == Gdk.EventType.KEY_RELEASE and result.get("pressed"):
            result["keyboard"] = True
            GLib.timeout_add(120, Gtk.main_quit)
    return True


w.connect("button-release-event", pointer)
w.connect("scroll-event", scroll)
w.connect("key-press-event", key)
w.connect("key-release-event", key)
w.connect("destroy", Gtk.main_quit)
GLib.timeout_add_seconds(16, Gtk.main_quit)
w.show_all()
Gtk.main()
print(json.dumps(result))
