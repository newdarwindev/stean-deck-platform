"""A single gallery window, with a fitted viewport for original artwork."""

import json
from pathlib import Path
import subprocess
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, Gtk, GdkPixbuf, GdkX11

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "monitoring")]
from design import style, button, label, column
from scenes import draw

BOOK = json.loads((HERE / "index.json").read_text(encoding="utf-8"))
NAMES = list(BOOK)


def art(item):
    if "sheet" in item:
        sheet = item["sheet"]
        x, y, w, h = cell(sheet, item["cell"])
        return GdkPixbuf.Pixbuf.new_from_file(str(HERE / (sheet + ".png"))), x, y, w, h
    source = GdkPixbuf.PixbufLoader.new_with_type("svg")
    source.set_size(1920, 1240)
    source.write(draw(item["scene"]).encode("utf-8"))
    source.close()
    pix = source.get_pixbuf()
    return pix, 0, 0, pix.get_width(), pix.get_height()


def cell(sheet, number):
    rows = (0, 375, 795, 1254) if sheet == "blueprints" else (0, 418, 836, 1254)
    y, x = divmod(number, 3)
    return x * 418 + 2, rows[y] + 2, 414, rows[y + 1] - rows[y] - 4


class Gallery(Gtk.Window):
    def __init__(self, name):
        super().__init__()
        style(self)
        self.set_focus_on_map(True)
        self.set_default_size(760, 540)
        self.connect("destroy", Gtk.main_quit)
        outer = column(10, 13)
        self.add(outer)
        row = Gtk.Box(spacing=8)
        row.add(label("STUDIO", "eyebrow"))
        self.heading = label("", "title", trim=True)
        row.pack_start(self.heading, True, True, 2)
        self.count = label("", "mono muted")
        row.add(self.count)
        for text, action, tip in [
            ("←", lambda _: self.step(-1), "Previous image"),
            ("→", lambda _: self.step(1), "Next image"),
            ("Close", lambda _: self.destroy(), "Escape"),
        ]:
            row.add(button(text, action, tip))
        outer.add(row)
        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self.paint)
        self.area.set_size_request(100, 95)
        outer.pack_start(self.area, True, True, 0)
        labelbar = Gtk.Box(spacing=10)
        self.tag = label("", "accent")
        self.tag.set_selectable(True)
        labelbar.add(self.tag)
        self.kind = label("", "muted", trim=True)
        labelbar.pack_start(self.kind, True, True, 0)
        self.badge = label("", "eyebrow", 1)
        labelbar.add(self.badge)
        outer.add(labelbar)
        self.prompt = label("")
        self.prompt.set_line_wrap(True)
        self.prompt.set_max_width_chars(42)
        self.prompt.set_selectable(True)
        outer.add(self.prompt)
        self.connect("key-press-event", self.press)
        self.add_events(Gdk.EventMask.PROPERTY_CHANGE_MASK)
        self.connect("property-notify-event", self.change)
        self.select(name)

    def select(self, name):
        item = BOOK[name]
        self.picture = art(item)
        self.index = NAMES.index(name)
        self.heading.set_text(item["title"])
        self.count.set_text(f"{self.index + 1:02} / {len(NAMES)}")
        self.kind.set_text(item["style"])
        self.tag.set_text(".img " + name)
        self.badge.set_text("IMAGEGEN" if "sheet" in item else "VECTOR")
        self.prompt.set_text(item["body"])
        self.area.queue_draw()
        self.set_title("Stean Studio · " + name)

    def change(self, _, event):
        if event.atom.name() != "_STEAN_ART":
            return False
        wid = str(GdkX11.X11Window.get_xid(self.get_window()))
        value = subprocess.run(
            ["xprop", "-id", wid, "_STEAN_ART"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        name = value.stdout.partition(' = "')[2].partition('"')[0]
        if name in BOOK:
            self.select(name)
            self.present()
        return True

    def step(self, n):
        self.select(NAMES[(self.index + n) % len(NAMES)])

    def press(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            self.destroy()
        elif event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.step(1 if event.keyval == Gdk.KEY_Right else -1)
        else:
            return False
        return True

    def paint(self, area, context):
        pix, x, y, w, h = self.picture
        width, height = area.get_allocated_width(), area.get_allocated_height()
        scale = min(width / w, height / h)
        context.set_source_rgb(0.045, 0.078, 0.123)
        context.paint()
        context.translate((width - w * scale) / 2, (height - h * scale) / 2)
        context.scale(scale, scale)
        context.rectangle(0, 0, w, h)
        context.clip()
        Gdk.cairo_set_source_pixbuf(context, pix, -x, -y)
        context.paint()
        return False


if __name__ == "__main__":
    Gallery(sys.argv[1]).show_all()
    Gtk.main()
