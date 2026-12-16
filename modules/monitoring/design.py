"""Shared GTK styling for the managed monitoring desktops."""

import sys
import socket
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop/viewer"))
from tones import ACCENT, BORDER, CANVAS, SURFACE, TINT

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, Pango

CSS = b"""
window, viewport, scrolledwindow, .background, notebook > stack {
    background:#111a24; color:#e5edf5;
}
window, label, button, treeview { font: 9pt "DejaVu Sans"; }
window.compact, window.compact label, window.compact button { font-size: 8pt; }
label { color: #e5edf5; }
label.title, .compact label.title { font-weight: bold; font-size: 13pt; color:#f5f9fd; }
label.eyebrow, .compact label.eyebrow { font-size: 8pt; font-weight: bold; letter-spacing: 1px; color:#65ceff; }
label.host-left, .compact label.host-left { color: @LEFT@; }
label.metric { font: bold 14pt "DejaVu Sans"; color: #f4f9ff; }
label.muted { color:#a6b8ca; }
label.live { color:#86dfc9; }
label.warning { color:#ffd098; }
label.danger { color:#ff8698; }
label.accent { color:#70d3ff; }
label.mono { font-family: "JetBrainsMono Nerd Font Mono", "DejaVu Sans Mono", monospace; }
.card { background:#162539; border: 1px solid #243852; border-radius:8px; padding:9px 12px; }
.compact .card { padding:6px 8px; }
.rail { background:#121e29; padding:9px; }
separator { min-height:1px; min-width:1px; background:#283c55; }
button, button.link, combobox button.combo, notebook header {
    background:#192b40; border:1px solid @BORDER@; border-radius:6px;
    box-shadow:none; text-shadow:none; padding:5px 9px; min-height:0; min-width:0;
}
.compact button, .compact button.link, .compact combobox button.combo { padding:4px 6px; }
button:hover, button.link:hover { background:#203b57; border-color:#4388b1; }
button:focus { outline:2px solid @ACCENT@; outline-offset:-2px; }
button.selected, button:checked { background:#16425d; border-color:@ACCENT@; box-shadow:inset 0 0 0 1px @ACCENT@; }
button.selected label, button:checked label { color:@ACCENT@; }
button.link label { color:#93e2ff; }
notebook > header tab:checked { box-shadow:inset 0 -2px @ACCENT@; }
button:disabled label { color:#7d94af; }
treeview.view, textview, textview text { background:#121e29; color:#e5edf5; border-color:#263a53; }
textview text { font: 9pt "JetBrainsMono Nerd Font Mono", "DejaVu Sans Mono", monospace; }
treeview.view:selected, treeview.view:selected:focus { background:#1e5071; color:#f3fbff; }
treeview.view:hover { background:#182f48; }
treeview header button {
    background:#1c2c3a; border:0; border-bottom:1px solid #34506d; border-radius:0; padding:5px 3px;
}
treeview header button label, .compact treeview header button label {
    font-weight:bold; color:#c4d3df; font-size:8pt;
}
scrollbar, scrollbar trough { background:#111a24; }
scrollbar slider { background:#3e5775; min-height:10px; min-width:5px; border-radius:5px; }
progressbar.horizontal trough { min-width: 34px; }
progressbar trough { background:#293e55; border:0; min-height:5px; }
progressbar progress { border:0; background:#57c5f6; min-height:5px; }
progressbar.warning progress { background:#f7c36c; }
progressbar.danger progress { background:#ff8196; }
notebook > header { padding:0; background:#101d2d; border:0; }
notebook > header tab { min-height:24px; padding:2px 8px; }
tooltip, tooltip.background { background:#172b42; color:#e3eefb; }
"""


def host_styles(name):
    data = CSS.replace(b"@LEFT@", ACCENT["left"].encode())
    data = data.replace(b"@ACCENT@", ACCENT.get(name, ACCENT["viewer"]).encode())
    data = data.replace(b"@BORDER@", BORDER.get(name, BORDER["viewer"]).encode())
    if name not in ("left", "right"):
        return data
    return (
        data.replace(CANVAS.encode(), SURFACE[name].encode())
        .replace(b"#16425d", TINT[name].encode())
        .replace(b"#162539", TINT[name].encode())
        .replace(b"#192b40", TINT[name].encode())
    )


def style(window, compact=False, extra=b""):
    provider = Gtk.CssProvider()
    provider.load_from_data(host_styles(socket.gethostname().split(".")[0]) + extra)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    if compact:
        window.get_style_context().add_class("compact")
    window.set_focus_on_map(False)


def label(text, classes="", align=0, trim=False):
    widget = Gtk.Label(label=text, xalign=align)
    for name in classes.split():
        widget.get_style_context().add_class(name)
    if trim:
        widget.set_ellipsize(Pango.EllipsizeMode.END)
        widget.set_tooltip_text(text)
    return widget


def button(text, handler, tooltip=None):
    widget = Gtk.Button(label=text)
    widget.connect("clicked", handler)
    if tooltip:
        widget.set_tooltip_text(tooltip)
    return widget


def column(gap=6, margin=0, card=False):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=gap, margin=margin)
    if card:
        widget.get_style_context().add_class("card")
    return widget


def tone(widget, name):
    context = widget.get_style_context()
    for css in ("muted", "live", "warning", "danger", "accent"):
        if css != name:
            context.remove_class(css)
    context.add_class(name)
