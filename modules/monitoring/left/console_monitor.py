"""Read Langfuse observations in the signed-in target's GTK desktop."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
from urllib.parse import quote

import gi
from observation_model import COLUMNS, cells, index, linked, tool_details
from Xlib import Xatom, display as x11

gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, GLib, Gtk, Pango

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from observations_api import Project

ENVIRONMENTS = ("codex-cli-direct", "default")


class Monitor:
    def __init__(self, compact):
        self.project = Project()
        self.environment = ENVIRONMENTS[0]
        self.generation = 0
        self.inflight = set()
        self.samples = {}
        self.offsets = {}
        self.window = Gtk.Window(title="Langfuse Monitor")
        self.window.set_default_size(720, 420)
        self.window.connect("destroy", Gtk.main_quit)
        style = Gtk.CssProvider()
        css = """
window, box, scrolledwindow, treeview { background-color: #101923; color: #e5eff7; }
treeview:selected { background-color: #34506b; color: white; }
treeview header button, button { background: #1e3243; color: #9ce8e3; }
label { color: #bcf0ee; }
treeview, treeview header button label { font-size: %spt; }
"""
        style.load_from_data((css % ("7.5" if compact else "9.4")).encode())
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.window.add(box)
        self.status = Gtk.Label(label="Connecting")
        box.pack_start(self.status, False, False, 0)
        self.switch = Gtk.Button(label=self.environment + " ⇄")
        self.switch.connect("clicked", self.toggle)
        box.pack_start(self.switch, False, False, 0)
        self.store = Gtk.ListStore(*([str] * len(COLUMNS)), str)
        tree = Gtk.TreeView(model=self.store)
        for number, (_, field, width) in enumerate(COLUMNS):
            renderer = Gtk.CellRendererText(ellipsize=Pango.EllipsizeMode.END)
            column = Gtk.TreeViewColumn(field, renderer, text=number)
            column.set_resizable(True)
            column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            column.set_fixed_width(round(width * 0.80) if compact else width)
            tree.append_column(column)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.add(tree)
        box.pack_start(self.scroll, True, True, 0)
        tree.connect("row-activated", self.show_record)
        box.pack_start(
            Gtk.LinkButton(
                uri=(Path.home() / ".local/state/stean/report.html").as_uri(),
                label="Full monitor",
            ),
            False,
            False,
            0,
        )
        self.window.show_all()
        self.x = x11.Display()
        self.xwin = self.x.create_resource_object(
            "window", GdkX11.X11Window.get_xid(self.window.get_window())
        )
        self.atom = self.x.intern_atom("_STEAN_MONITOR_STATE")
        self.refresh()
        GLib.timeout_add_seconds(5, self.refresh)

    def show_record(self, _tree, path, _column):
        record = json.loads(self.store[path][-1])
        row = record["observation"]
        dialog = Gtk.Dialog(title="Observation", transient_for=self.window, modal=True)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.set_default_size(620, 500)
        body = dialog.get_content_area()
        scroll = Gtk.ScrolledWindow()
        text = Gtk.TextView(
            editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR
        )
        text.get_buffer().set_text(json.dumps(record, ensure_ascii=False, indent=2))
        scroll.add(text)
        body.pack_start(scroll, True, True, 4)
        link = Gtk.LinkButton(
            uri=f"{self.project.trace_url}/{quote(row['traceId'], safe='')}",
            label="Open trace",
        )
        body.pack_start(link, False, False, 4)
        dialog.show_all()
        dialog.run()
        dialog.destroy()

    def render(self, message, stamp, rows):
        self.status.set_text(
            f"{message} · {stamp} · {len(rows)} observations" if stamp else message
        )
        self.xwin.change_property(
            self.atom,
            Xatom.STRING,
            8,
            json.dumps(
                {
                    "status": message,
                    "sample": stamp,
                    "rows": len(rows),
                    "environment": self.environment,
                }
            ).encode(),
        )
        self.x.flush()

    def fill(self, rows, offset):
        self.store.clear()
        tools = index(rows)
        for row in rows:
            detail = {"observation": row, "tools": tool_details(linked(row, tools))}
            self.store.append(cells(row, tools) + [json.dumps(detail)])
        adjustment = self.scroll.get_hadjustment()
        sequence = self.generation

        def restore():
            if self.generation == sequence:
                adjustment.set_value(offset)
            return False

        GLib.idle_add(restore)

    def display(self, request, rows):
        self.inflight.discard(request)
        if request != (self.environment, self.generation):
            return False
        stamp, old_rows = self.samples.get(self.environment, ("", []))
        if rows is None:
            self.render("STALE" if stamp else "OFFLINE", stamp, old_rows)
            return False
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        self.samples[self.environment] = stamp, rows
        self.fill(rows, self.scroll.get_hadjustment().get_value())
        self.render("LIVE" if rows else "EMPTY", stamp, rows)
        return False

    def collect(self, request):
        try:
            rows = self.project.observations(request[0])
        except (OSError, ValueError, KeyError):
            rows = None
        GLib.idle_add(self.display, request, rows)

    def refresh(self):
        request = self.environment, self.generation
        if request not in self.inflight:
            self.inflight.add(request)
            threading.Thread(target=self.collect, args=(request,), daemon=True).start()
        return True

    def toggle(self, _button):
        self.offsets[self.environment] = self.scroll.get_hadjustment().get_value()
        self.environment = ENVIRONMENTS[1 - ENVIRONMENTS.index(self.environment)]
        self.generation += 1
        self.switch.set_label(self.environment + " ⇄")
        stamp, rows = self.samples.get(self.environment, ("", []))
        self.fill(rows, self.offsets.get(self.environment, 0))
        self.render("REFRESHING", stamp, rows)
        self.refresh()


if __name__ == "__main__":
    Monitor("--rdp" in sys.argv)
    Gtk.main()
