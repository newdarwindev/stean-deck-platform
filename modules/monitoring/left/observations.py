"""Project-scoped, responsive Langfuse monitor for a persistent Xfce session."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from threading import Thread
from urllib.parse import quote

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import GdkX11, GLib, Gtk, Pango
from Xlib import Xatom, display as x11

from activity import detail, key as row_key, summary
from observation_table import (
    TIMESTAMPS,
    TOKENS,
    fields,
    observation_cells,
    observation_tools,
    tools_by_parent,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design import button, column, label, style, tone
from observations_api import Project
from browsers import open_managed

CONFIG = Path.home() / ".config/stean"
STATE = Path.home() / ".local/state/stean"
CATALOG = (
    ("monitor.json", "Conversations"),
    ("diagnostics.json", "Diagnostics"),
    ("archive.json", "Archive"),
)
SUMMARY = (
    ("utc", "UTC", 72),
    ("host", "Host", 57),
    ("message", "Activity", 90),
    ("tool", "Tool / type", 88),
    ("reply", "Reply", 80),
)


class Pane(Gtk.Window):
    def __init__(self):
        super().__init__(title="Langfuse Monitor")
        self.set_default_size(660, 420)
        style(
            self,
            True,
            b"""
        treeview.view {font: 9pt "DejaVu Sans";}
        treeview.view.small {font-size:8pt;}
        treeview.view.all {font-size:7.5pt;}
        """,
        )
        self.projects = {}
        self.names = {}
        for file, name in CATALOG:
            if (CONFIG / file).is_file():
                client = Project(file)
                self.projects[client.project] = client
                self.names[client.project] = name
        self.selected = (next(iter(self.projects)), "codex-cli-direct")
        self.generation = 0
        self.inflight = set()
        self.discovering = False
        self.inventory = {}
        self.read = {}
        self.cache = {}
        self.last_rows = []
        self.columns = None
        self.column_widgets = {}
        self.offsets = {}
        self.chosen = {}
        self.restore_offset_source = None
        self.table_offset = (0, 0)
        self.full = False
        self.switching = False
        self.options = []
        self.current_status = "PENDING"
        self.current_stamp = None

        box = column(7, 10)
        self.add(box)
        line = Gtk.Box(spacing=7)
        line.pack_start(label("Langfuse", "title"), False, False, 0)
        self.status = label("Connecting", "muted", 1, trim=True)
        self.status.set_tooltip_text(
            "Last successful sample in UTC · refresh every five seconds"
        )
        line.pack_start(self.status, True, True, 0)
        box.pack_start(line, False, False, 0)
        filters = Gtk.Box(spacing=6)
        self.project = Gtk.ComboBoxText()
        self.env = Gtk.ComboBoxText()
        for pid, name in self.names.items():
            self.project.append(pid, name)
        self.project.set_active(0)
        self.project.set_tooltip_text("Switch project")
        self.env.set_tooltip_text("Environment and distinct trace count")
        for renderer in self.env.get_cells():
            renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
        self.project.connect("changed", self.switch_project)
        self.env.connect("changed", self.switch_environment)
        filters.pack_start(self.project, False, False, 0)
        filters.pack_start(self.env, True, True, 0)
        self.mode = button(
            "All fields",
            self.toggle,
            "Toggle between grouped activity and every API field",
        )
        filters.pack_end(self.mode, False, False, 0)
        box.pack_start(filters, False, False, 0)
        self.sheet = Gtk.ScrolledWindow()
        self.sheet.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.table = Gtk.TreeView()
        self.table.set_enable_search(False)
        self.table.connect("row-activated", self.show_observation)
        self.table.get_selection().connect("changed", self.selection_changed)
        self.table.set_grid_lines(Gtk.TreeViewGridLines.HORIZONTAL)
        self.sheet.connect("size-allocate", self.resize)
        self.sheet.add(self.table)
        box.pack_start(self.sheet, True, True, 0)
        bottom = Gtk.Box(spacing=6)
        self.count = label("Awaiting sample", "muted", trim=True)
        bottom.pack_start(self.count, True, True, 0)
        self.inspect_button = button("Details", self.inspect)
        self.inspect_button.set_sensitive(False)
        bottom.pack_end(self.inspect_button, False, False, 0)
        link = Gtk.LinkButton.new_with_label(
            (STATE / "report.html").as_uri(), "Cluster report"
        )
        link.connect("activate-link", open_managed, "health")
        bottom.pack_end(link, False, False, 0)
        box.pack_start(bottom, False, False, 0)
        self.connect("destroy", Gtk.main_quit)
        self.draw_buttons()
        self.show_all()
        self.x = x11.Display()
        self.xwin = self.x.create_resource_object(
            "window", GdkX11.X11Window.get_xid(self.get_window())
        )
        self.atom = self.x.intern_atom("_STEAN_MONITOR_STATE")
        self.refresh()
        self.discover()
        GLib.timeout_add_seconds(5, self.refresh)
        GLib.timeout_add_seconds(15, self.discover)

    def discover(self):
        if self.discovering:
            return True
        self.discovering = True

        def collect():
            found = {}
            for pid, client in self.projects.items():
                try:
                    found[pid] = client.inventory()
                except (OSError, ValueError, KeyError, TypeError):
                    continue
            GLib.idle_add(self.catalog, found)

        Thread(target=collect, daemon=True).start()
        return True

    def catalog(self, found):
        self.discovering = False
        for pid, envs in found.items():
            for key in list(self.inventory):
                if key[0] == pid:
                    del self.inventory[key]
            self.inventory.update({(pid, env): item for env, item in envs.items()})
        self.draw_buttons()

    def environments(self, pid):
        return sorted(
            [k for k in self.inventory if k[0] == pid],
            key=lambda k: self.inventory[k]["latest"],
            reverse=True,
        )

    def draw_buttons(self):
        pid, env = self.selected
        options = self.environments(pid)
        if self.selected not in options:
            options.insert(0, self.selected)
        entries = []
        for key in options:
            item = self.inventory.get(key)
            caption = key[1]
            if item:
                seen = self.read.setdefault(key, set())
                if key == self.selected and self.get_mapped():
                    seen.update(item["traces"])
                caption += f"  ·  {len(item['traces']):,} traces"
                if unseen := len(item["traces"] - seen):
                    caption += f"  ·  {unseen:,} new"
            entries.append((key[1], caption))
        if (
            self.options == entries
            and self.project.get_active_id() == pid
            and self.env.get_active_id() == env
        ):
            return
        self.switching = True
        self.options = entries
        self.project.set_active_id(pid)
        self.env.remove_all()
        for value, caption in entries:
            self.env.append(value, caption)
        self.env.set_active_id(env)
        self.switching = False

    def switch_project(self, combo):
        pid = combo.get_active_id()
        if not self.switching and pid:
            choices = self.environments(pid)
            default = (
                "default" if self.names[pid] == "Diagnostics" else "codex-cli-direct"
            )
            self.select(choices[0] if choices else (pid, default))

    def switch_environment(self, combo):
        if not self.switching and combo.get_active_id():
            self.select((self.selected[0], combo.get_active_id()))

    def remember(self):
        self.offsets[self.selected, self.full] = self.viewport_offset()
        model, it = self.table.get_selection().get_selected()
        if it is not None:
            self.chosen[self.selected, self.full] = model[it][-1]

    def select(self, key):
        if key != self.selected:
            self.remember()
            self.generation += 1
            self.selected = key
            rows, stamp = self.cache.get(key, ([], None))
            self.populate(rows, switch=True)
            self.show_status("CACHED" if stamp else "PENDING", stamp)
            self.draw_buttons()
            self.refresh()

    def toggle(self, _button):
        self.remember()
        self.full = not self.full
        self.mode.set_label("Summary" if self.full else "All fields")
        self.populate(self.last_rows, switch=True)
        self.show_status(self.current_status, self.current_stamp)

    def refresh(self):
        key, token = self.selected, self.generation
        if token in self.inflight:
            return True
        self.inflight.add(token)
        latest = self.inventory.get(key, {}).get("latest")

        def collect():
            try:
                kwargs = {}
                if latest:
                    start = datetime.fromisoformat(latest) - timedelta(days=30)
                    kwargs["fromStartTime"] = start.isoformat()
                client = self.projects[key[0]]
                rows = client.observations(key[1], **kwargs)
                for row in rows:
                    row["_trace_url"] = (
                        f"{client.trace_url}/{quote(row['traceId'], safe='')}"
                    )
            except (KeyError, ValueError, OSError, TypeError):
                rows = None
            GLib.idle_add(self.display, key, token, rows)

        Thread(target=collect, daemon=True).start()
        return True

    def show_status(self, status, stamp):
        self.current_status = status
        self.current_stamp = stamp
        count = len(self.last_rows)
        project = self.names[self.selected[0]]
        text = f"●  {status}" + (f"  ·  {stamp}" if stamp else "")
        self.status.set_text(text)
        tone(
            self.status,
            {"LIVE": "live", "OFFLINE": "danger", "STALE": "warning"}.get(
                status, "muted"
            ),
        )
        total = len(self.table.get_model()) if self.table.get_model() is not None else 0
        self.count.set_text(
            f"{total} rows   ·   {count} observations"
            if total != count
            else f"{count} observations"
        )
        self.xwin.change_property(
            self.atom,
            Xatom.STRING,
            8,
            json.dumps(
                dict(
                    status=status,
                    sample=stamp,
                    rows=count,
                    visible=total,
                    project=project,
                    environment=self.selected[1],
                    mode="all" if self.full else "summary",
                )
            ).encode(),
        )
        self.x.flush()

    def display(self, key, token, rows):
        self.inflight.discard(token)
        if token != self.generation or key != self.selected:
            return
        if rows is None:
            prior = self.cache.get(key)
            self.show_status(
                "STALE" if prior else "OFFLINE", prior[1] if prior else None
            )
            return
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        self.cache[key] = rows, stamp
        if rows != self.last_rows or self.columns is None:
            self.populate(rows)
        self.show_status("LIVE" if rows else "EMPTY", stamp)

    def resize(self, _widget, rect):
        if self.full or self.columns != SUMMARY:
            return
        ctx = self.table.get_style_context()
        if rect.width < 625:
            ctx.add_class("small")
        else:
            ctx.remove_class("small")
        room = max(0, rect.width - 18 - sum(col[2] for col in SUMMARY))
        for (name, _, base), percent in zip(SUMMARY, (1, 5, 40, 14, 40)):
            column_widget = self.column_widgets[name]
            value = base + room * percent // 100
            if column_widget.get_fixed_width() != value:
                column_widget.set_fixed_width(value)

    def populate(self, rows, switch=False):
        if not switch:
            self.remember()
        offset = self.offsets.get((self.selected, self.full), (0, 0))
        selected = self.chosen.get((self.selected, self.full))
        columns = fields(rows) if self.full else SUMMARY
        if columns != self.columns:
            ctx = self.table.get_style_context()
            if self.full:
                ctx.add_class("all")
            else:
                ctx.remove_class("all")
            for col in self.table.get_columns():
                self.table.remove_column(col)
            self.column_widgets.clear()
            for n, (name, title, size) in enumerate(columns):
                cell = Gtk.CellRendererText(
                    ellipsize=Pango.EllipsizeMode.END,
                    xpad=5,
                    ypad=3 if self.full else 5,
                )
                if name in TIMESTAMPS | TOKENS | {"utc"}:
                    cell.set_property("family", "DejaVu Sans Mono")
                if name in {"host", "tool", "utc"}:
                    cell.set_property(
                        "foreground",
                        {"host": "#75dfbc", "tool": "#c8afff", "utc": "#90b0cd"}[name],
                    )
                field = Gtk.TreeViewColumn(title, cell, text=n)
                field.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                field.set_fixed_width(
                    round(size * 0.8) if self.full and name not in TIMESTAMPS else size
                )
                field.set_resizable(self.full)
                field.set_reorderable(self.full)
                self.table.append_column(field)
                self.column_widgets[name] = field
            self.columns = columns
        store = Gtk.ListStore(*([str] * len(columns)), str)
        if self.full:
            groups = tools_by_parent(rows)
            entries = [
                (
                    row_key(r),
                    observation_cells(r, columns, observation_tools(r, groups)),
                )
                for r in rows
            ]
        else:
            entries = summary(rows)
        choice = None
        for key, values in entries:
            it = store.append([*values, key])
            if key == selected:
                choice = it
        self.last_rows = rows
        self.table.set_model(store)
        if choice is not None:
            self.table.get_selection().select_iter(choice)
        elif entries:
            self.table.get_selection().select_path(Gtk.TreePath.new_first())
        self.table_offset = offset
        if self.restore_offset_source is None:
            self.restore_offset_source = GLib.idle_add(
                self.restore_viewport_offset, priority=GLib.PRIORITY_LOW
            )

    def viewport_offset(self):
        if self.table.get_model() is None or self.restore_offset_source is not None:
            return self.table_offset
        return (
            self.sheet.get_hadjustment().get_value(),
            self.sheet.get_vadjustment().get_value(),
        )

    def restore_viewport_offset(self):
        self.restore_offset_source = None
        x, y = self.table_offset
        self.sheet.get_hadjustment().set_value(x)
        self.sheet.get_vadjustment().set_value(y)
        return False

    def selection_changed(self, selection):
        self.inspect_button.set_sensitive(selection.count_selected_rows() > 0)

    def inspect(self, _button):
        model, it = self.table.get_selection().get_selected()
        if it is not None:
            self.show_observation(self.table, model.get_path(it), None)

    def show_observation(self, table, path, _column):
        selected = table.get_model()[path][-1]
        row = next((r for r in self.last_rows if row_key(r) == selected), None)
        if not row:
            return
        dialog = Gtk.Dialog(title="Observation", transient_for=self, modal=True)
        dialog.set_default_size(
            min(740, self.get_screen().get_width() - 38),
            min(570, self.get_screen().get_height() - 40),
        )
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        body = dialog.get_content_area()
        body.set_border_width(12)
        body.set_spacing(8)
        header = Gtk.Box(spacing=8)
        header.pack_start(
            label(row.get("name") or row["type"], "title", trim=True), True, True, 0
        )
        link = Gtk.LinkButton.new_with_label(row["_trace_url"], "Open trace ↗")
        link.connect("activate-link", open_managed, "home")
        header.pack_end(link, False, False, 0)
        body.pack_start(header, False, False, 0)
        tabs = Gtk.Notebook()
        body.pack_start(tabs, True, True, 0)
        chat, tools, events = detail(row, self.last_rows)
        payload = {k: v for k, v in row.items() if not k.startswith("_")}
        for title, value in (
            ("Activity", chat),
            (f"Tools · {len(tools)}", tools or "No linked tools in this sample"),
            (f"Trace · {len(events)}", events),
            ("Record", payload),
        ):
            scroll = Gtk.ScrolledWindow()
            text = Gtk.TextView(
                editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR
            )
            text.set_left_margin(10)
            text.set_top_margin(10)
            text.get_buffer().set_text(
                value
                if isinstance(value, str)
                else json.dumps(value, ensure_ascii=False, indent=2)
            )
            scroll.add(text)
            tabs.append_page(scroll, Gtk.Label(label=title))
        dialog.show_all()
        dialog.run()
        dialog.destroy()


if __name__ == "__main__":
    pane = Pane()
    Gtk.main()
