"""Read Langfuse observations in the signed-in target's GTK desktop."""

import sys
import json
from pathlib import Path
import threading
from observation_model import COLUMNS, cells, index
import urllib.parse

from datetime import datetime, timezone

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from observations_api import Project

project = Project()
environment = "codex-cli-direct"
style = Gtk.CssProvider()
style.load_from_data(b"""
window, box, scrolledwindow, treeview { background-color: #101923; color: #e5eff7; }
treeview:selected { background-color: #34506b; color: white; }
treeview header button, button { background: #1e3243; color: #9ce8e3; }
label { color: #bcf0ee; }
treeview { font-size: 8pt; }
""")
Gtk.StyleContext.add_provider_for_screen(
    Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
)
window = Gtk.Window(title="Langfuse Monitor")
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
window.add(box)
status = Gtk.Label(label="Connecting")
box.pack_start(status, False, False, 0)
switch = Gtk.Button(label=environment + " ⇄")
box.pack_start(switch, False, False, 0)
store = Gtk.ListStore(*([str] * len(COLUMNS)), str)
tree = Gtk.TreeView(model=store)
for number, (_, field, width) in enumerate(COLUMNS):
    col = Gtk.TreeViewColumn(field, Gtk.CellRendererText(), text=number)
    col.set_resizable(True)
    col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
    col.set_fixed_width(max(50, round(width * 0.80)))
    tree.append_column(col)
scroll = Gtk.ScrolledWindow()
scroll.add(tree)
box.pack_start(scroll, True, True, 0)
last = ""
busy = False


def show_record(tree, path, column):
    dialog = Gtk.MessageDialog(
        transient_for=window, buttons=Gtk.ButtonsType.CLOSE, text="Observation"
    )
    dialog.format_secondary_text(store[path][-1])
    row = json.loads(store[path][-1])
    trace = urllib.parse.quote(row["traceId"], safe="")
    link = Gtk.LinkButton(
        uri=f"{project.origin}/project/{project.project}/traces/{trace}",
        label="Open trace",
    )
    dialog.get_content_area().add(link)
    link.show()
    dialog.run()
    dialog.destroy()


def display(selected, rows):
    global last, busy
    busy = False
    if selected != environment:
        return False
    if rows is None:
        status.set_text("STALE · " + last if last else "OFFLINE")
        return False
    last = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
    status.set_text(f"LIVE · {last} · {len(rows)} observations")
    store.clear()
    tools = index(rows)
    for row in rows:
        store.append(cells(row, tools) + [json.dumps(row, indent=2)])
    return False


def collect(selected):
    try:
        rows = project.observations(selected)
    except (OSError, ValueError, KeyError):
        rows = None
    GLib.idle_add(display, selected, rows)


def refresh():
    global busy
    if not busy:
        busy = True
        threading.Thread(target=collect, args=(environment,), daemon=True).start()
    return True


def toggle(_button):
    global environment, last
    environment = "default" if environment == "codex-cli-direct" else "codex-cli-direct"
    switch.set_label(environment + " ⇄")
    last = ""
    store.clear()
    refresh()


switch.connect("clicked", toggle)
box.pack_start(
    Gtk.LinkButton(
        uri=(Path.home() / ".local/state/stean/report.html").as_uri(),
        label="Full monitor",
    ),
    False,
    False,
    0,
)
tree.connect("row-activated", show_record)
window.connect("destroy", Gtk.main_quit)
window.set_default_size(720, 420)
window.show_all()
refresh()
GLib.timeout_add_seconds(5, refresh)
Gtk.main()
