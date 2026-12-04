"""Host the scrollable guest panels on managed Xfce workspaces."""

import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import GdkX11, GdkPixbuf, Gdk, GLib, Gtk

base = Path(__file__).resolve().parent
title = sys.argv[1]
style = Gtk.CssProvider()
style.load_from_data(
    b"window,viewport,box,textview,textview text {background:#101923;color:#edf3fc} textview {font:10pt monospace} button {color:#67dfff}"
)
Gtk.StyleContext.add_provider_for_screen(
    Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
)
window = Gtk.Window(title=title)
window.set_focus_on_map(False)
window.set_default_size(480, 400)
scroll = Gtk.ScrolledWindow()
window.add(scroll)
children = []
if title in ("Resources", "Console resources"):
    canvas = Gtk.DrawingArea()
    canvas.set_size_request(488, 1050)
    scroll.add(canvas)
    mode = Gtk.ComboBoxText()
    for choice in ("auto", "compact", "expanded"):
        mode.append_text(choice)
    mode.set_active(0)
    if title == "Console resources":
        window.remove(scroll)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        window.add(box)
        mode.set_tooltip_text("Console display density")
        box.pack_start(mode, False, False, 0)
        box.pack_start(scroll, True, True, 0)
    last_density = None

    def start(*_):
        global last_density
        if not canvas.get_realized():
            return True
        config = base / "conky.conf"
        density = mode.get_active_text()
        if title == "Console resources":
            config = base.parent / "left/conky.conf"
            if density == "auto":
                screen = window.get_screen()
                density = (
                    "compact"
                    if screen.get_width() < 1280 or screen.get_height() < 1000
                    else "expanded"
                )
        if density != last_density or not children or children[0].poll() is not None:
            if children:
                old = children.pop()
                if old.poll() is None:
                    old.terminate()
                    old.wait(timeout=4)
            children.append(
                subprocess.Popen(
                    [
                        "conky",
                        "-c",
                        str(config),
                        "-w",
                        str(GdkX11.X11Window.get_xid(canvas.get_window())),
                    ],
                    env=dict(os.environ, STEAN_CONKY_MODE=density),
                )
            )
            last_density = density
        return True

    canvas.connect("realize", start)
    mode.connect("changed", start)
    GLib.timeout_add_seconds(3, start)
elif title == "Engineering KPIs":
    from kpi_data import model
    from kpi_chart import pixels

    data = model()
    rgb, width, height = pixels(data)
    pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(rgb),
        GdkPixbuf.Colorspace.RGB,
        False,
        8,
        width,
        height,
        width * 3,
    )
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    scroll.add(box)
    box.pack_start(Gtk.Image.new_from_pixbuf(pixbuf), False, False, 0)

    def show_receipt(button, path):
        dialog = Gtk.Dialog(title=path.name, transient_for=window)
        dialog.set_default_size(560, 410)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        viewport = Gtk.ScrolledWindow()
        body = Gtk.TextView(
            editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR
        )
        body.get_buffer().set_text(path.read_text())
        viewport.add(body)
        dialog.get_content_area().pack_start(viewport, True, True, 0)
        dialog.show_all()
        dialog.run()
        dialog.destroy()
        return True

    for project, summary in data.items():
        for row in summary.get("attempts", []):
            name = row["evidence_url"]
            link = Gtk.LinkButton.new_with_label(
                (base / "fixtures" / name).as_uri(),
                f"{project} · run {row['run_id']} / {row['attempt']} · {row['checked_out_sha'][:8]} · workflow receipt",
            )
            link.connect("activate-link", show_receipt, base / "fixtures" / name)
            link.set_halign(Gtk.Align.START)
            box.pack_start(link, False, False, 0)
else:
    from fleet import get, repository_text

    view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
    view.set_left_margin(12)
    view.set_top_margin(12)
    scroll.add(view)

    def update():
        last = ""
        delay = 5
        while True:
            try:
                last = repository_text(get("/snapshot"))
                value = last
                delay = 5
            except (ValueError, KeyError, OSError):
                value = "STALE · Local fixture provider unavailable\n" + last
                delay = min(60, delay * 2)
            GLib.idle_add(view.get_buffer().set_text, value)
            time.sleep(delay)

    threading.Thread(target=update, daemon=True).start()
window.connect("destroy", Gtk.main_quit)
window.show_all()
Gtk.main()
for child in children:
    child.terminate()
