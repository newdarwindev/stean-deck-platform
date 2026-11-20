"""Read Langfuse observations in the signed-in target's GTK desktop."""
import base64
import json
from pathlib import Path
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

config = json.loads((Path.home()/".config/stean/monitor.json").read_text())
auth = base64.b64encode((config["public"] + ":" + config["secret"]).encode()).decode()
fields = ["startTime", "name", "type", "model", "input", "output", "totalUsage", "traceId", "id"]
window = Gtk.Window(title="Langfuse Monitor")
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
window.add(box)
status = Gtk.Label(label="Connecting")
box.pack_start(status, False, False, 0)
store = Gtk.ListStore(*([str] * len(fields)), str)
tree = Gtk.TreeView(model=store)
for index, field in enumerate(fields):
    col = Gtk.TreeViewColumn(field, Gtk.CellRendererText(), text=index)
    col.set_resizable(True)
    col.set_fixed_width(140)
    tree.append_column(col)
scroll = Gtk.ScrolledWindow()
scroll.add(tree)
box.pack_start(scroll, True, True, 0)
last = ""
busy = False


def show_record(tree, path, column):
    dialog = Gtk.MessageDialog(transient_for=window, buttons=Gtk.ButtonsType.CLOSE, text="Observation")
    dialog.format_secondary_text(store[path][-1])
    dialog.run()
    dialog.destroy()


def display(rows):
    global last, busy
    busy = False
    if rows is None:
        status.set_text("STALE · " + last if last else "OFFLINE")
        return False
    last = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
    status.set_text(f"LIVE · {last} · {len(rows)} observations")
    store.clear()
    for row in rows:
        store.append([str(row.get(key, ""))[:240] for key in fields]+[json.dumps(row, indent=2)])
    return False


def collect():
    args = urllib.parse.urlencode({"limit":60,"environment":"codex-cli-direct","fields":"core,basic,time,io,model,usage,metadata"})
    req = urllib.request.Request(config["origin"]+"/api/public/v2/observations?"+args,headers={"Authorization":"Basic "+auth})
    try:
        with urllib.request.urlopen(req,timeout=4) as stream:
            rows = json.load(stream)["data"]
    except (OSError,ValueError,KeyError):
        rows = None
    GLib.idle_add(display,rows)


def refresh():
    global busy
    if not busy:
        busy = True
        threading.Thread(target=collect,daemon=True).start()
    return True

tree.connect("row-activated",show_record)
window.connect("destroy",Gtk.main_quit)
window.set_default_size(720,420)
window.show_all()
refresh()
GLib.timeout_add_seconds(5,refresh)
Gtk.main()
