"""Responsive viewport for the three unmodified Conky/Cairo canvases."""

from io import BytesIO
import math
import cairo
from gi.repository import Gtk, GLib
from conky_adapter import SIZES, bands


class Canvas(Gtk.DrawingArea):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.image = None
        self.extent = SIZES[kind][1]
        self.reflow_pending = False
        self.set_size_request(1, 120)
        self.connect("draw", self.draw_panel)
        self.connect("size-allocate", self.resize_panel)
        self.get_accessible().set_name(
            {
                "clock": "World clock, system vitals and services",
                "kpi": "Two projects with change, timing, test, coverage and latency receipts",
                "repos": "Repository, job and commit inventory",
            }[kind]
        )

    def load(self, raw, height=None):
        image = cairo.ImageSurface.create_from_png(BytesIO(raw))
        width, full = SIZES[self.kind]
        if image.get_width() * full != image.get_height() * width:
            raise ValueError("Incorrect Conky canvas dimensions")
        self.image = image
        self.extent = height or full
        self.resize_panel(self, self.get_allocation())
        self.queue_draw()
        return False

    def resize_panel(self, _, area):
        if area.width >= 100 and not self.reflow_pending:
            # GTK ignores a resize requested from inside size-allocate. A
            # wide first frame can otherwise leave a whole blank third row.
            self.reflow_pending = True
            GLib.idle_add(self.reflow)

    def reflow(self):
        self.reflow_pending = False
        _, height = bands(self.kind, self.get_allocated_width(), self.extent)
        height = math.ceil(height)
        if self.get_size_request().height != height:
            self.set_size_request(1, height)
        return False

    def draw_panel(self, _, ctx):
        if not self.image:
            return False
        area = self.get_allocation()
        sections, _ = bands(self.kind, area.width, self.extent)
        density = self.image.get_width() / SIZES[self.kind][0]
        for x, y, w, h, dx, dy, scale in sections:
            ctx.save()
            ctx.rectangle(dx, dy, w * scale, h * scale)
            ctx.clip()
            ctx.translate(dx, dy)
            ctx.scale(scale / density, scale / density)
            ctx.set_source_surface(self.image, -x * density, -y * density)
            ctx.get_source().set_filter(cairo.FILTER_BILINEAR)
            ctx.paint()
            ctx.restore()
        return False
