"""Host the scrollable guest panels on managed Xfce workspaces."""
from pathlib import Path
import subprocess
import sys

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GdkX11, GLib, Gtk

base = Path(__file__).resolve().parent
title = sys.argv[1]
window = Gtk.Window(title=title)
window.set_focus_on_map(False)
window.set_default_size(480, 400)
scroll = Gtk.ScrolledWindow()
window.add(scroll)
children = []
if title == "Resources":
    canvas = Gtk.DrawingArea()
    canvas.set_size_request(488, 1050)
    scroll.add(canvas)
    def start(widget):
        children.append(subprocess.Popen([
            "conky", "-c", str(base/"conky.conf"), "-w",
            str(widget.get_window().get_xid())]))
    canvas.connect("realize", start)
else:
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
    scroll.add(view)
    view.get_buffer().set_text(title+"\nLocal fixture provider unavailable")
window.connect("destroy", Gtk.main_quit)
window.show_all()
Gtk.main()
for child in children:
    child.terminate()
