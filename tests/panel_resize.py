"""Exercise the real GTK height after changing the number of KPI bands."""

import math
import sys
import time
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

sys.path.insert(0, "/opt/stean/modules/monitoring/right")
from panel_canvas import Canvas, bands

window = Gtk.OffscreenWindow()
scroll = Gtk.ScrolledWindow()
scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
scroll.set_overlay_scrolling(True)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=11)
canvas = Canvas("kpi")
button = Gtk.Button(label="Receipt")
for child in (canvas, button):
    box.pack_start(child, False, False, 0)
scroll.add(box)
window.add(scroll)
window.show_all()
for width in (594, 912, 608, 1250):
    window.set_size_request(width, 475)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        available = canvas.get_allocated_width()
        expected = math.ceil(bands("kpi", available, 270)[1])
        if (
            width - 24 <= available <= width
            and canvas.get_allocated_height() == expected
            and button.get_allocation().y == expected + 11
        ):
            break
        time.sleep(0.02)
    else:
        raise AssertionError(
            (
                width,
                available,
                expected,
                canvas.get_allocated_height(),
                button.get_allocation().y,
            )
        )
window.destroy()
print("Verified receipt position after four narrow and wide GTK allocations")
