"""Host the scrollable guest panels on managed Xfce workspaces."""
from pathlib import Path
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GdkX11, GdkPixbuf, Gdk, GLib, Gtk

base = Path(__file__).resolve().parent
title = sys.argv[1]
style = Gtk.CssProvider()
style.load_from_data(b"window,viewport,box,textview,textview text {background:#101923;color:#edf3fc} textview {font:10pt monospace} button {color:#67dfff}")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),style,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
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
elif title == "Engineering KPIs":
    from kpi_data import model
    from kpi_chart import pixels
    data = model()
    rgb,width,height=pixels(data)
    pixbuf=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(rgb),GdkPixbuf.Colorspace.RGB,
                                          False,8,width,height,width*3)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    scroll.add(box)
    box.pack_start(Gtk.Image.new_from_pixbuf(pixbuf),False,False,0)
    for project, summary in data.items():
        for row in summary.get("attempts",[]):
            name=row["evidence_url"]
            link=Gtk.LinkButton.new_with_label((base/"fixtures"/name).as_uri(),
                f"{project} · run {row['run_id']} / {row['attempt']} · {row['checked_out_sha'][:8]} · workflow receipt")
            link.set_halign(Gtk.Align.START)
            box.pack_start(link,False,False,0)
else:
    from fleet import get, repository_text
    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
    view.set_left_margin(12)
    view.set_top_margin(12)
    scroll.add(view)
    def update():
        last=""
        delay=5
        while True:
            try:
                last=repository_text(get("/snapshot"))
                value=last
                delay=5
            except (ValueError,KeyError,OSError):
                value="STALE · Local fixture provider unavailable\n"+last
                delay=min(60,delay*2)
            GLib.idle_add(view.get_buffer().set_text,value)
            time.sleep(delay)
    threading.Thread(target=update,daemon=True).start()
window.connect("destroy", Gtk.main_quit)
window.show_all()
Gtk.main()
for child in children:
    child.terminate()
