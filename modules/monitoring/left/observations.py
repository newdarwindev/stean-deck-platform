"""Stean data and window bindings for the packaged Langfuse Monitor GTK application."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from threading import Thread
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from session_capabilities import prepare_gtk

prepare_gtk()
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_foreign("cairo")
from gi.repository import Gdk, GdkX11, GLib, Gtk, Pango
from Xlib import Xatom

UPSTREAM = BASE.parents[1] / "packaged/langfuse-monitor"
sys.path.insert(0, str(UPSTREAM))

import langfuse_pane as monitor
import host_colors
import activity
from activity import detail, key as row_key
from browsers import open_managed, request
from design import label, button, SURFACE, TINT, ACCENT, BORDER
from observations_api import Project, scan_projects, FETCH_ERRORS
from monitor_data import (
    complete,
    strip_height,
    host_order,
    recent,
    opening,
    current,
    reading,
    recovered_exit,
    index_tools,
    fit_columns,
    activity_label,
)
from memory_guard import permitted, warning, WARN_MB, release_buffers

# The two short host names hash to nearly identical yellow hues. Use one
# guest namespace for the upstream palette in rows, rails, charts and cards.
reference_rgb = host_colors.host_rgb


def guest_rgb(name):
    label = host_colors.host_name(name)
    return reference_rgb("guest/" + label if label in {"left", "right"} else label)


host_colors.host_rgb = monitor.host_rgb = guest_rgb
direct_tools = monitor.tools_by_parent


def linked_tools(rows):
    return index_tools(rows, direct_tools)


# Both the packaged row renderer and our detail dialog use this same lineage.
activity.tools_by_parent = monitor.tools_by_parent = linked_tools

CONFIG = Path.home() / ".config/stean"
GRAPHS = Path("/var/lib/stean-graphs")
HEALTH = Path("/var/lib/stean-health/health.json")
CATALOG = (
    ("monitor.json", "Conversations"),
    ("diagnostics.json", "Diagnostics"),
    ("archive.json", "Archive"),
)
CSS = (
    b"""
#monitor { background:@LEFT@; }
#monitor label, #monitor button {font: 8.5pt Cantarell, sans-serif;}
#monitor .title {font-weight: bold; font-size: 10pt;}
#monitor .status {font-weight: bold;}
#monitor .memory-warning {font-weight: bold; padding: 1px 4px;}
#monitor .muted {font-size:8pt;}
#monitor .environment-name {font-weight: bold;}
#monitor button.project {background:@SURFACE@; padding:2px 6px; border-radius:4px;
    border:1px solid @BORDER@; min-width:0; min-height:0; text-shadow:none; box-shadow:none;}
#monitor button.project:hover {background:#294561;}
#monitor button.project:focus {outline:2px solid @ACCENT@;outline-offset:-2px;}
#monitor button.project.selected {background:@SURFACE@; border-color:@ACCENT@; box-shadow:inset 0 0 0 1px @ACCENT@;}
#monitor button.project.selected label {font-weight:bold; color:@ACCENT@;}
#monitor button.project:disabled label {color:#8997ac;}
#monitor.rdp-compact treeview header button {padding:0 2px; border:0; min-height:0;}
#monitor treeview header button label {font: bold 7.5pt Cantarell;}
#monitor treeview.view:selected, #monitor treeview.view:selected:focus {background:#1e5071;}
#monitor treeview.view {font-family:Cantarell,sans-serif;}
#monitor scrollbar slider {min-height:6px;min-width:6px; background:#466484;}
#monitor scrolledwindow, #monitor viewport, #monitor scrollbar {background:#111a24;}
dialog, dialog headerbar, dialog notebook > header {background:#162539; color:#e5edf5;}
dialog textview text {background:#101c2b; color:#dce8f6; font:9pt "JetBrainsMono Nerd Font Mono", monospace;}
""".replace(b"@LEFT@", SURFACE["left"].encode())
    .replace(b"@SURFACE@", TINT["left"].encode())
    .replace(b"@ACCENT@", ACCENT["left"].encode())
    .replace(b"@BORDER@", BORDER["left"].encode())
)


class Pane(monitor.Pane):
    """Use upstream controls, graphs, cell renderers, selection and arrival cues."""

    def __init__(self):
        super().__init__()
        self.set_decorated(True)
        self.set_keep_below(False)
        self.set_skip_taskbar_hint(False)
        self.set_skip_pager_hint(False)
        self.set_default_size(680, 500)
        self.get_child().set_border_width(6)
        self.get_child().set_spacing(2)
        self.get_style_context().add_class("rdp-compact")
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
        )
        self.projects = {}
        self.names = {}
        for file, name in CATALOG:
            if (CONFIG / file).is_file():
                client = Project(file)
                self.projects[client.project] = client
                self.names[client.project] = name
        if not self.projects:
            raise ValueError("No enrolled local monitor project")
        self.records = {}
        self.discovered = {}
        self.inflight = set()
        self.discovering = set()
        self.unavailable = set()
        self.cache = {}
        self.offsets = {}
        self.chosen = {}
        self.remembered = {}
        self.per_project = {}
        self.graph_stamps = {}
        self.width_bucket = 0
        self.field_order = ()
        self.expanded = False
        self.current_status = "PENDING"
        self.card_width = 350
        self.activity_label.set_max_width_chars(27)
        self.activity_label.set_width_chars(24)
        self.table.get_selection().connect("changed", self.selection_changed)
        self.tip_motion = 0
        self.tip_timer = None
        self.table.add_events(Gdk.EventMask.POINTER_MOTION_MASK)
        self.table.connect("motion-notify-event", self.pointed)
        self.table.set_has_tooltip(True)
        self.table.connect("query-tooltip", self.tooltip)
        self.project_buttons = {}
        self.filter_label.set_no_show_all(True)
        self.filter_label.hide()
        filters = self.filter_label.get_parent()
        filters.set_spacing(4)
        for i, (pid, name) in enumerate(self.names.items()):
            widget = button(
                name,
                lambda _, project=pid: self.open_project(project),
                f"Switch to {name}",
            )
            widget.get_style_context().add_class("project")
            filters.pack_start(widget, False, False, 0)
            filters.reorder_child(widget, i)
            self.project_buttons[pid] = widget
        self.memory_warning.get_parent().remove(self.memory_warning)
        self.memory_warning.set_ellipsize(Pango.EllipsizeMode.END)
        self.memory_warning.set_max_width_chars(55)
        self.memory_warning.set_xalign(1)
        self.service_events.get_parent().pack_end(self.memory_warning, False, False, 0)
        self.environment_status.set_no_show_all(True)
        self.environment_status.hide()
        footer = self.updated.get_parent()
        self.inspect_button = button(
            "Details", self.inspect, "Inspect the selected observation"
        )
        self.inspect_button.set_sensitive(False)
        self.expand_button = button("Expand", self.toggle, "Full monitor · F11")
        for widget in (self.inspect_button, self.expand_button):
            widget.get_style_context().add_class("project")
            footer.pack_end(widget, False, False, 0)
        self.connect("key-press-event", self.keypress)
        self.connect("destroy", self.quit)
        self.sheet.connect("size-allocate", self.reflow)
        self.host_strip.connect("size-allocate", self.resize_hosts)
        self.set_focus_on_map(False)
        self.show_all()
        self.xwin = self.connection.create_resource_object(
            "window", GdkX11.X11Window.get_xid(self.get_window())
        )
        self.atom = self.connection.intern_atom("_STEAN_MONITOR_STATE")
        self.open_project(next(iter(self.projects)))
        self.discover()
        self.sample_graphs()
        self.check_memory()
        GLib.timeout_add_seconds(5, self.request_refresh)
        GLib.timeout_add_seconds(15, self.discover)
        GLib.timeout_add_seconds(1, self.sample_graphs)
        GLib.timeout_add_seconds(1, self.check_memory)
        GLib.timeout_add(500, self.refresh_cues)

    def quit(self, *_):
        self.stop.set()
        if Gtk.main_level():
            Gtk.main_quit()

    def open_report(self, _button):
        request("report")
        return True

    def toggle(self, *_):
        self.expanded = not self.expanded
        (self.fullscreen if self.expanded else self.unfullscreen)()
        self.expand_button.set_label("Tile" if self.expanded else "Expand")
        self.publish()
        return True

    def keypress(self, _widget, event):
        if event.keyval == Gdk.KEY_F11 or (
            self.expanded and event.keyval == Gdk.KEY_Escape
        ):
            return self.toggle()
        return False

    def reflow(self, _widget, rect):
        bucket = (rect.width // 12, rect.width >= 645, rect.width >= 880)
        if self.width_bucket != bucket:
            self.width_bucket = bucket
            self.size_columns(rect.width)
            for pid, widget in self.project_buttons.items():
                name = self.names[pid]
                widget.set_label(
                    "Chats" if name == "Conversations" and rect.width < 555 else name
                )
        return False

    def activity_caption(self):
        super().activity_caption()
        shown = self.activity_label.get_text()
        corrected = activity_label(shown, self.activity_hosts)
        if corrected != shown:
            self.activity_label.set_text(corrected)
            self.activity_label.set_tooltip_text(
                "Only attributed hosts are counted. Grey also includes traces without host information."
            )

    def size_host_strip(self, _widget, allocation):
        height = strip_height(allocation.height)
        if self.host_strip.get_size_request().height != height:
            self.host_strip.set_size_request(-1, height)

    def resize_hosts(self, *_):
        length = max((len(g["threads"]) for g in self.host_groups), default=1)
        extent = max(300, self.host_strip.get_allocated_width())
        columns = max(1, min(len(self.host_groups), extent // 226))
        self.card_width = extent // columns
        self.host_canvas.set_size_request(
            self.card_width * max(1, len(self.host_groups)), 32 + 16 * length
        )

    def update_hosts(self, rows, status, now):
        super().update_hosts(rows, status, now)
        self.host_groups.sort(key=host_order)
        self.resize_hosts()
        return False

    def draw_hosts(self, widget, cr):
        # Keep at least one actual thread visible in a 45–95 px RDP strip.
        # The packaged collector supplies all identity, activity and age data.
        cr.set_source_rgb(0.06, 0.10, 0.14)
        cr.paint()
        now = time.time()
        stale = self.host_error or not self.host_checked or now - self.host_checked > 20
        w = self.card_width

        def text(x, y, value, size=10, tint=(0.77, 0.84, 0.91), bold=False):
            cr.select_font_face("DejaVu Sans", 0, 1 if bold else 0)
            cr.set_font_size(size)
            cr.set_source_rgb(*tint)
            cr.move_to(x, y)
            cr.show_text(value)

        def graph(x, y, bins, width, shade):
            peak = max(1, max(bins))
            step = width / len(bins)
            for index, n in enumerate(bins):
                height = max(1, 11 * n / peak)
                cr.set_source_rgba(*shade, 0.9 if n else 0.24)
                cr.rectangle(x + index * step, y - height, max(1, step - 1), height)
                cr.fill()

        if not self.host_groups:
            text(8, 16, "HOST / MODEL / THREADS", 11, bold=True)
            text(8, 33, self.host_error or "No observations in the last five minutes")
        for i, group in enumerate(self.host_groups):
            x = i * w
            name = group["host"]
            shade = guest_rgb(name)
            cr.save()
            cr.rectangle(x, 0, w - 4, widget.get_allocated_height())
            cr.clip()
            cr.set_source_rgb(*monitor.host_background(name))
            cr.paint()
            cr.set_source_rgb(*shade)
            cr.rectangle(x, 0, 3, widget.get_allocated_height())
            cr.fill()
            text(x + 8, 12, name.upper(), 11, shade, True)
            model = group["model"]
            cr.select_font_face("DejaVu Sans", 0, 0)
            cr.set_font_size(10)
            if cr.text_extents(model)[4] > w - 140:
                while model and cr.text_extents(model + "…")[4] > w - 140:
                    model = model[:-1]
                model += "…"
            text(x + 59, 12, model)
            text(
                x + w - 76,
                12,
                "STALE" if stale else f"{sum(group['bins'])} evt / 5m",
                10,
                (1, 0.76, 0.41) if stale else shade,
            )
            count = len(group["threads"])
            text(x + 8, 27, f"{count} thread{'' if count == 1 else 's'}")
            graph(x + 83, 27, group["bins"], w - 94, shade)
            tracks = sorted(
                group["threads"].values(), key=lambda item: item["latest"], reverse=True
            )
            for j, track in enumerate(tracks):
                y = 43 + 16 * j
                age = max(0, int(now - track["latest"]))
                text(
                    x + 8,
                    y,
                    track["id"][-10:],
                    10,
                    shade if not stale and age < 20 else (0.72, 0.8, 0.88),
                )
                graph(x + 83, y, track["bins"], w - 134, shade)
                text(x + w - 44, y, f"{age}s")
            cr.restore()
        return False

    def pointed(self, *_):
        self.tip_motion = time.monotonic()
        return False

    def expire_tip(self):
        if time.monotonic() - self.tip_motion < 5:
            return True
        self.tip_timer = None
        Gtk.Tooltip.trigger_tooltip_query(self.get_display())
        return False

    def tooltip(self, table, x, y, keyboard, tooltip):
        if keyboard or time.monotonic() - self.tip_motion >= 5:
            return False
        position = table.get_path_at_pos(
            *table.convert_widget_to_bin_window_coords(x, y)
        )
        if not position:
            return False
        path, column, _, _ = position
        key = next((key for key, w in self.column_widgets.items() if w is column), None)
        if key is None:
            return False
        index = next(i for i, spec in enumerate(self.columns) if spec[0] == key)
        value = table.get_model()[path][index]
        if not value or value == "—":
            return False
        if self.tip_timer is None:
            self.tip_timer = GLib.timeout_add_seconds(1, self.expire_tip)
        tooltip.set_text(column.get_title() + "  ·  " + value)
        table.set_tooltip_cell(tooltip, path, column, None)
        return True

    def size_columns(self, width):
        if not self.column_widgets:
            return
        fitted = fit_columns(width)
        order = tuple(key for key, *_ in fitted)
        prior = None
        for key, title, size in fitted:
            widget = self.column_widgets[key]
            if order != self.field_order:
                self.table.move_column_after(widget, prior)
            prior = widget
            widget.set_title(title)
            widget.set_fixed_width(size)
        self.field_order = order

    def populate(self, rows):
        previous = self.columns
        if not previous:
            self.table.hide()
        super().populate(rows)
        self.table.show()
        if self.columns != previous:
            self.field_order = ()
            for column in self.column_widgets.values():
                for cell in column.get_cells():
                    cell.set_property("ypad", 1)
                    cell.set_property("xpad", 3)
            self.size_columns(self.sheet.get_allocated_width())
        selected = self.chosen.get(self.selection)
        if selected and not self.table.get_selection().count_selected_rows():
            for index, row in enumerate(rows):
                if row["_key"] == selected:
                    self.table.get_selection().select_path(
                        Gtk.TreePath.new_from_indices([index])
                    )
                    break

    def check_memory(self):
        rss = monitor.memory_tree_mb()
        if not permitted(rss):
            self.quit()
            return False
        warn = rss > WARN_MB
        context = self.memory_warning.get_style_context()
        for name, visible in (("muted", not warn), ("memory-warning", warn)):
            (context.add_class if visible else context.remove_class)(name)
        text = warning(rss) if warn else f"Monitor  {rss:.1f} MB RSS"
        self.memory_warning.set_text(text)
        self.memory_warning.set_tooltip_text(text + " · Process tree including helpers")
        self.memory_warning.show()
        return True

    def sample_graphs(self):
        now = time.time()
        for kind, ttl in (("threads", 20), ("history", 150)):
            snapshot = reading(GRAPHS / (kind + ".json"))
            try:
                good = current(snapshot, now, ttl)
                signature = (snapshot.get("checked"), good)
                if signature == self.graph_stamps.get(kind):
                    continue
                self.graph_stamps[kind] = signature
                fn = self.update_hosts if kind == "threads" else self.update_activity
                if "rows" in snapshot:
                    fn(snapshot["rows"], "OK", snapshot["end"])
                if not good:
                    fn(
                        None,
                        "Stale · last measurements"
                        if "rows" in snapshot
                        else "Activity unavailable",
                        0,
                    )
            except (TypeError, ValueError, KeyError):
                self.graph_stamps.pop(kind, None)
        self.service_snapshot = reading(HEALTH).get("services")
        self.update_services()
        if event := recovered_exit(self.service_snapshot, datetime.now(timezone.utc)):
            # Keep the packaged monitor's full tooltip with reason and exit code.
            self.service_events.set_text(event)
        if self.get_allocated_width() < 590:
            text = self.services.get_text()
            self.services.set_text(
                text.replace("Web ready", "Web ✓")
                .replace("Worker ready", "Worker ✓")
                .replace("Collector reachable", "Collector ✓")
            )
        return True

    def discover(self):
        if self.stop.is_set():
            return False
        scan_projects(
            self.projects, self.discovering, GLib.idle_add, self.discovered_project
        )
        return True

    def discovered_project(self, pid, envs):
        self.discovering.discard(pid)
        if self.stop.is_set():
            return False
        GLib.idle_add(release_buffers)
        widget = self.project_buttons[pid]
        if envs is not None:
            self.unavailable.discard(pid)
            self.records[pid] = envs
            self.discovered[pid] = datetime.now(timezone.utc)
            widget.set_tooltip_text(f"{self.names[pid]} · {len(envs)} environments")
        else:
            self.unavailable.add(pid)
            widget.set_tooltip_text("Environment inventory unavailable")
        widget.set_sensitive(bool(self.records.get(pid)) or pid == self.selection[0])
        if self.selection[0] == pid:
            self.open_project(pid, self.selection[1])
        return False

    def open_project(self, pid, env=None):
        previous = self.selection[0]
        if previous and previous != pid:
            self.per_project[previous] = self.read_traces
            self.read_traces = self.per_project.get(pid, {})
            self.environment_order = []
        self.inventory_project = pid
        self.catalog_checked = self.discovered.get(pid)
        self.catalog_status = (
            "OK"
            if pid not in self.unavailable and self.catalog_checked
            else "Inventory pending"
            if pid in self.discovering
            else "Inventory unavailable"
        )
        self.inventory_status = self.catalog_status
        records = self.records.get(pid, {})
        self.inventory = {name: d["traces"] for name, d in records.items()}
        self.inventory_latest = {
            name: d.get("latest", "") for name, d in records.items()
        }
        env = opening(records, env or self.remembered.get(pid))
        if not env:
            env = self.remembered.get(pid, "codex-cli-direct")
            self.inventory.setdefault(env, set())
        for item, tab in self.project_buttons.items():
            context = tab.get_style_context()
            (context.add_class if item == pid else context.remove_class)("selected")
        self.select_environment(env)
        self.update_environment_buttons()

    def ordered_environments(self):
        self.environment_order = [
            env for env in self.environment_order if env in self.inventory
        ]
        self.environment_order.extend(
            sorted(
                self.inventory.keys() - set(self.environment_order),
                key=lambda env: self.inventory_latest.get(env, ""),
                reverse=True,
            )
        )
        return self.environment_order

    def update_environment_buttons(self):
        super().update_environment_buttons()
        for env, widget in self.environment_buttons.items():
            project = self.names[self.inventory_project]
            if self.catalog_status == "OK":
                seen = self.read_traces.get(env, set())
                detail = f"{project} · {env} · {len(self.inventory[env]):,} traces · {len(self.inventory[env] - seen):,} unread\nChecked {self.catalog_checked:%H:%M:%S}Z · refresh 15s"
            else:
                detail = f"{project} · {env} · {self.catalog_status}"
                widget.set_counts(None, 0)
            widget.get_accessible().set_name(detail)
            widget.set_tooltip_text(detail)
            widget.focus_description.set_text(detail)

    def select_environment(self, environment):
        next_key = (self.inventory_project, environment)
        if self.selection == next_key:
            return
        self.offsets[self.selection] = self.viewport_offset()
        self.remembered[next_key[0]] = environment
        super().select_environment(environment)
        prior = self.cache.get(next_key)
        if prior:
            rows, stamp = prior
            self.update(next_key, dict(status="OK", rows=rows), stamp)
            self.badge.set_text("◷ Cached")
            self.badge.get_style_context().remove_class("live")
            self.current_status = "CACHED"
        else:
            self.current_status = "PENDING"
        self.table_offset = self.offsets.get(next_key, (0, 0))
        self.publish()
        self.request_refresh()

    def publish(self):
        rows = len(self.last_rows or [])
        self.xwin.change_property(
            self.atom,
            Xatom.STRING,
            8,
            json.dumps(
                dict(
                    status=self.current_status,
                    sample=self.last_success.strftime("%H:%M:%SZ")
                    if self.last_success
                    else None,
                    rows=rows,
                    fields=list(self.field_order),
                    selected=bool(self.table.get_selection().count_selected_rows()),
                    offset=[round(v) for v in self.viewport_offset()],
                    project=self.names[self.selection[0]],
                    environment=self.selection[1],
                    mode="expanded" if self.expanded else "monitor",
                    hosts=len(self.host_groups),
                    bins=len(self.activity_bins),
                )
            ).encode(),
        )
        self.connection.flush()

    def request_refresh(self):
        key, token = self.selection, self.selection_generation
        if key in self.inflight or self.stop.is_set():
            return True
        self.inflight.add(key)
        latest = self.records.get(key[0], {}).get(key[1], {}).get("latest")
        previous = self.cache.get(key, (None,))[0]

        def collect():
            try:
                rows = recent(self.projects[key[0]], key[1], latest, previous)
            except FETCH_ERRORS:
                rows = None
            GLib.idle_add(self.apply_rows, key, token, rows)

        Thread(target=collect, daemon=True).start()
        return True

    def apply_rows(self, key, token, rows):
        self.inflight.discard(key)
        if key != self.selection or self.stop.is_set():
            return False
        if token != self.selection_generation:
            self.request_refresh()
            return False
        checked = datetime.now(timezone.utc)
        if rows is not None:
            if self.cache.get(key, (None,))[0] is not rows:
                GLib.idle_add(release_buffers)
            self.cache[key] = rows, checked
        offset = self.table_offset if self.table.get_model() is None else None
        self.update(
            key,
            dict(
                status="OK" if rows is not None else "Observations unavailable",
                rows=rows or [],
            ),
            checked,
            token,
        )
        if offset is not None:
            self.table_offset = offset
        if rows is None:
            self.current_status = "STALE" if self.last_success else "OFFLINE"
        else:
            self.current_status = "LIVE" if rows else "EMPTY"
            self.hint.set_text(
                f"{len(rows)} observations · {len({r['traceId'] for r in rows})} traces in sample · Double-click for details  ·  More fields →"
            )
        self.publish()
        return False

    def selection_changed(self, selection):
        self.inspect_button.set_sensitive(selection.count_selected_rows() > 0)
        model, it = selection.get_selected()
        if it is not None:
            self.chosen[self.selection] = model[it][-1]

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
        row = complete(row)
        trace = [complete(r) for r in self.last_rows if r["traceId"] == row["traceId"]]
        chat, tools, events = detail(row, trace)
        payload = {k: v for k, v in row.items() if not k.startswith("_")}
        if row.get("_raw_metadata") is not None:
            payload["metadata"] = row["_raw_metadata"]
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
        GLib.idle_add(release_buffers)


if __name__ == "__main__":
    pane = Pane()
    if not pane.stop.is_set():
        try:
            Gtk.main()
        finally:
            pane.stop.set()
            pane.connection.close()
