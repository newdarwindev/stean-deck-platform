"""Display project-qualified Langfuse observations in the local Xfce session."""
import sys
import json
from pathlib import Path
from datetime import datetime,timezone,timedelta
from threading import Thread
from urllib.parse import quote
import gi
gi.require_version("Gtk","3.0")
from gi.repository import Gtk, GLib, Pango
from observation_table import TIMESTAMPS,TOKENS,fields,observation_cells,observation_tools,tools_by_parent,tool_details
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from observations_api import Project

RDP_SCALE=.8
CELL_XPAD=4
DESKTOP_COLUMN_WIDTHS={}
STYLE = b'''
#monitor { background: #111a24; color: #e5edf5; font: 10pt Cantarell, sans-serif; }
#monitor label { color: #e5edf5; }
#monitor .title { font-size: 17pt; font-weight: 700; letter-spacing: -0.4px; color: #f5f9fd; }
#monitor .muted { color: #a6b8ca; }
#monitor .filter-label { font-weight: 600; }
#monitor .environment-check { font-size: 7pt; }
#monitor .status {
    font-size: 9pt; font-weight: 700;
    background: #1d2a38; border-radius: 14px; padding: 3px 10px;
}
#monitor .status.live { background: #15332f; color: #86dfc9; }
#monitor .status.warning { background: #3b2e22; color: #ffd098; }
#monitor treeview.view { background: #121e29; color: #dbe6ef; border-color: #263747; }
#monitor treeview.view:selected { background: #24433f; color: #ffffff; }
#monitor treeview header button {
    background: #1c2c3a; border: 0; border-bottom: 1px solid #35495a; border-radius: 0;
    box-shadow: none; padding: 6px 4px; min-height: 0;
}
#monitor treeview header button label { font-size: 9pt; font-weight: 700; color: #c4d3df; }
#monitor separator { background: #2a3b4b; min-height: 1px; }
#monitor button.link { border: 0; background: none; box-shadow: none; padding: 2px 0; min-height: 0; }
#monitor button.link label { color: #86dfc9; font-weight: 600; }
#monitor button.link:hover label, #monitor button.link:focus label { text-decoration-line: underline; }
#monitor button.environment {
    border: 1px solid #314357; border-radius: 7px; background: #1a2735;
    box-shadow: none; padding: 4px 8px; min-height: 0;
}
#monitor button.environment:hover { background: #243649; }
#monitor button.environment:focus { outline: 1px dashed #a3e9d7; outline-offset: -3px; }
#monitor button.environment.selected { border-color: #69bba8; background: #1c3938; }
#monitor .environment-name { font-weight: 700; }
#monitor .environment-total, #monitor .environment-unread {
    font-size: 9pt; border-radius: 8px; padding: 1px 5px;
}
#monitor .environment-total { background: #26394b; color: #cad8e4; }
#monitor .selected .environment-total { background: #284c49; color: #d4ede6; }
#monitor .environment-unread { background: #443522; color: #ffdcad; font-weight: 700; }
#monitor.rdp-compact, #monitor.rdp-compact treeview.view { font-size: 7.5pt; }
#monitor.rdp-compact .title { font-size: 12pt; }
#monitor.rdp-compact .status, #monitor.rdp-compact .environment-total,
#monitor.rdp-compact .environment-unread, #monitor.rdp-compact treeview header button label {
    font-size: 7.5pt;
}
#monitor.rdp-compact button.environment { padding: 2px 6px; }
#monitor.rdp-compact treeview header button { padding: 3px 2px; }
'''


def label(value='', style=''):
    widget = Gtk.Label(label=value, xalign=0)
    if style:
        widget.get_style_context().add_class(style)
    return widget


class EnvironmentButton(Gtk.Button):
    def __init__(self, environment):
        super().__init__()
        self.environment = environment
        self.get_style_context().add_class('environment')
        content = Gtk.Box(spacing=6)
        name = label(environment, 'environment-name')
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_single_line_mode(True)
        content.pack_start(name, True, True, 0)
        self.total = label(style='environment-total')
        self.total.set_no_show_all(True)
        content.pack_start(self.total, False, False, 0)
        self.unread = label(style='environment-unread')
        self.unread.set_no_show_all(True)
        content.pack_start(self.unread, False, False, 0)
        self.add(content)
        content.show_all()

    def set_counts(self, total, unread):
        self.total.set_text(f'{total:,}' if total is not None else '')
        self.total.set_visible(total is not None)
        self.unread.set_text(f'🔔 {unread:,}' if unread else '')
        self.unread.set_visible(unread > 0)



class Pane(Gtk.Window):
    def __init__(self):
        super().__init__(title="Langfuse Monitor")
        self.set_focus_on_map(False)
        self.set_name("monitor")
        self.get_style_context().add_class("rdp-compact")
        css=Gtk.CssProvider()
        css.load_from_data(STYLE)
        Gtk.StyleContext.add_provider_for_screen(self.get_screen(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        clients=[Project()]
        if (Path.home()/".config/stean/archive.json").exists():
            clients.append(Project("archive.json"))
        self.projects={p.project:p for p in clients}
        self.selected=(clients[0].project,"codex-cli-direct")
        self.generation=0
        self.inflight=set()
        self.discovering=False
        self.inventory={}
        self.read={}
        self.cache={}
        self.last_rows=[]
        self.columns=None
        self.column_widgets={}
        self.restore_offset_source=None
        self.table_offset=None
        self.beside_conky=False
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=4)
        box.set_border_width(5)
        self.add(box)
        self.status=Gtk.Label(label="Connecting")
        box.pack_start(self.status,False,False,0)
        strip=Gtk.ScrolledWindow()
        strip.set_policy(Gtk.PolicyType.AUTOMATIC,Gtk.PolicyType.NEVER)
        self.buttons=Gtk.Box(spacing=3)
        strip.add(self.buttons)
        box.pack_start(strip,False,False,0)
        self.sheet=Gtk.ScrolledWindow()
        self.table=Gtk.TreeView()
        self.table.connect("row-activated",self.show_observation)
        self.sheet.add(self.table)
        box.pack_start(self.sheet,True,True,0)
        box.pack_start(Gtk.LinkButton.new_with_label((Path.home()/".local/state/stean/report.html").as_uri(),"Full monitor"),False,False,0)
        self.connect("destroy",Gtk.main_quit)
        self.show_all()
        self.refresh()
        self.discover()
        GLib.timeout_add_seconds(5,self.refresh)
        GLib.timeout_add_seconds(15,self.discover)

    def discover(self):
        if self.discovering:
            return True
        self.discovering=True
        def collect():
            found={}
            for pid,client in self.projects.items():
                try:
                    found[pid]=client.inventory()
                except (OSError,ValueError,KeyError):
                    continue
            GLib.idle_add(self.catalog,found)
        Thread(target=collect,daemon=True).start()
        return True

    def catalog(self,found):
        self.discovering=False
        for pid,environments in found.items():
            for key in list(self.inventory):
                if key[0]==pid:
                    del self.inventory[key]
            self.inventory.update({(pid,env):item for env,item in environments.items()})
        self.draw_buttons()

    def draw_buttons(self):
        for b in self.buttons.get_children():
            b.destroy()
        for key,item in sorted(self.inventory.items(),key=lambda pair:pair[1]["latest"],reverse=True):
            read=self.read.setdefault(key,set())
            if key==self.selected and self.get_mapped():
                read.update(item["traces"])
            caption=f"{key[0]} / {key[1]} · {len(item['traces'])} traces"
            if unread:=len(item["traces"]-read):
                caption+=f" · {unread} unread"
            b=Gtk.Button(label=caption)
            b.set_tooltip_text(f"{key[0]} / {key[1]}")
            b.connect("clicked",lambda _,selected=key:self.select(selected))
            self.buttons.pack_start(b,False,False,0)
        self.buttons.show_all()

    def select(self,key):
        if key!=self.selected:
            self.generation+=1
            self.selected=key
            rows,stamp=self.cache.get(key,([],None))
            self.populate(rows)
            self.status.set_text(f"{key[0]} · {stamp or 'Connecting'}")
            self.draw_buttons()
            self.refresh()

    def refresh(self):
        key=self.selected
        token=self.generation
        if token in self.inflight:
            return True
        self.inflight.add(token)
        latest=self.inventory.get(key,{}).get("latest")
        def collect():
            try:
                kwargs={}
                if latest:
                    start=datetime.fromisoformat(latest)-timedelta(days=30)
                    kwargs["fromStartTime"]=start.isoformat()
                client=self.projects[key[0]]
                rows=client.observations(key[1],**kwargs)
                for r in rows:
                    r["_trace_url"]=f"{client.origin}/project/{quote(key[0],safe='')}/traces/{quote(r['traceId'],safe='')}"
            except (KeyError,ValueError,OSError):
                rows=None
            GLib.idle_add(self.display,key,token,rows)
        Thread(target=collect,daemon=True).start()
        return True

    def display(self,key,token,rows):
        self.inflight.discard(token)
        if token!=self.generation or key!=self.selected:
            return
        if rows is None:
            prior=self.cache.get(key)
            self.status.set_text(f"{key[0]} · STALE · {prior[1]}" if prior else f"{key[0]} · OFFLINE")
            return
        stamp=datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        self.cache[key]=rows,stamp
        self.status.set_text(f"{key[0]} · LIVE · {stamp} · {len(rows)} observations")
        if rows!=self.last_rows or self.columns is None:
            self.populate(rows)

    def populate(self, rows):
        offset = self.viewport_offset()
        columns = fields(rows)
        if columns != self.columns:
            scale = 1 if self.beside_conky else RDP_SCALE
            widths = DESKTOP_COLUMN_WIDTHS.copy() if self.beside_conky else {}
            widths.update((key, column.get_fixed_width()) for key, column in self.column_widgets.items())
            for column in self.table.get_columns():
                self.table.remove_column(column)
            self.column_widgets.clear()
            for index, (key, title, width) in enumerate(columns):
                renderer = Gtk.CellRendererText(
                    ellipsize=Pango.EllipsizeMode.END, xpad=round(CELL_XPAD * scale), ypad=round(3 * scale))
                if key in TIMESTAMPS or key in TOKENS:
                    renderer.set_property('family', 'Fira Code')
                if key == 'startTime' and self.beside_conky:
                    renderer.set_property('xalign', 1.0)
                column = Gtk.TreeViewColumn(title, renderer, text=index)
                column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                default_width = width if key in TIMESTAMPS else round(width * scale)
                column.set_fixed_width(widths.get(key, default_width))
                column.set_resizable(True)
                column.set_reorderable(True)
                self.table.append_column(column)
                self.column_widgets[key] = column
            self.columns = columns

        model, current = self.table.get_selection().get_selected()
        selected = model[current][-1] if current is not None else None
        store = Gtk.ListStore(*([str] * len(columns)), str)
        selection = None
        self.tool_groups = tools_by_parent(rows)
        for row in rows:
            values = observation_cells(row, columns, observation_tools(row, self.tool_groups))
            key = row.get('_key', row.get('id', ''))
            it = store.append([*values, key])
            if key == selected:
                selection = it
        self.table.set_model(store)
        if selection is not None:
            self.table.get_selection().select_iter(selection)
        self.last_rows = rows

        self.table_offset = offset
        if self.restore_offset_source is None:
            self.restore_offset_source = GLib.idle_add(self.restore_viewport_offset, priority=GLib.PRIORITY_LOW)

    def viewport_offset(self):
        if self.table.get_model() is None or self.restore_offset_source is not None:
            return self.table_offset
        return self.sheet.get_hadjustment().get_value(), self.sheet.get_vadjustment().get_value()

    def restore_viewport_offset(self):
        self.restore_offset_source = None
        if self.table.get_model() is not None:
            if self.table_offset is None:
                # Keep the trailing seconds in view at startup. Scrolling left reveals the full timestamp.
                seconds = self.table.create_pango_layout('00')
                font = seconds.get_context().get_font_description().copy()
                font.set_family('Fira Code')
                seconds.set_font_description(font)
                seconds_width, _ = seconds.get_pixel_size()
                started_width = self.column_widgets['startTime'].get_width()
                self.table_offset = (max(0, started_width - seconds_width - CELL_XPAD - 1), 0)
            horizontal, vertical = self.table_offset
            self.sheet.get_hadjustment().set_value(horizontal)
            self.sheet.get_vadjustment().set_value(vertical)
        return False

    def show_observation(self, table, path, _column):
        observation_id = table.get_model()[path][-1]
        row = next((row for row in self.last_rows if row.get('_key', row.get('id')) == observation_id), None)
        if row is None:
            return
        dialog = Gtk.Dialog(title=f'{row.get("name") or row.get("type") or "Observation"} · Langfuse',
                            transient_for=self, modal=True)
        dialog.set_default_size(min(760,self.get_screen().get_width()-48), min(570,self.get_screen().get_height()-64))
        dialog.add_button('Close', Gtk.ResponseType.CLOSE)
        box = dialog.get_content_area()
        box.set_border_width(12)
        trace_link = Gtk.LinkButton(uri=row['_trace_url'], label='Open in Langfuse ↗')
        box.pack_start(trace_link, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        text = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        details = {key: value for key, value in row.items() if not key.startswith('_')}
        if row.get('type') != 'TOOL' and (tools := observation_tools(row, self.tool_groups)):
            details = {'sampledToolActivity': tool_details(tools), **details}
        text.get_buffer().set_text(json.dumps(details, ensure_ascii=False, indent=2))
        scroll.add(text)
        box.pack_start(scroll, True, True, 0)
        dialog.show_all()
        dialog.run()
        dialog.destroy()


if __name__=="__main__":
    pane=Pane()
    Gtk.main()
