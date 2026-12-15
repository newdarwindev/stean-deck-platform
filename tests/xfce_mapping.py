"""Exercise the real Xfwm map path on an isolated X11 screen."""

import os
import subprocess
import sys
from pathlib import Path
import time
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkVnc", "2.0")
from gi.repository import Gtk, GtkVnc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop"))
from placement import (
    configure_display,
    fullscreen_on_secondary_monitor,
    before_mapping,
    accept_input,
)


def shell(*args):
    return subprocess.check_output(args, text=True, timeout=4).strip()


def spin(duration):
    end = time.monotonic() + duration
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


def focus():
    return shell("xprop", "-root", "_NET_CURRENT_DESKTOP", "_NET_ACTIVE_WINDOW")


if (
    os.environ.get("STEAN_ISOLATED_X") != "1"
    or os.environ["DISPLAY"].split(".")[0] == ":0"
):
    sys.exit("Use an isolated Xvfb and session bus")
shell("wmctrl", "-n", "4")
other = Gtk.Window(title="Original window")
other.show_all()
spin(0.25)
shell("wmctrl", "-a", "Original window")
spin(0.25)
before = focus()
assert hex(other.get_window().get_xid()) in before, before
for _ in range(3):
    window = Gtk.Window(title="Workstation mapping check")
    display = GtkVnc.Display()
    configure_display(display, True)
    window.add(display)
    wid = before_mapping(window, 3)
    fullscreen_on_secondary_monitor(window)
    window.show_all()
    window.set_focus(display)
    for i in range(18):
        spin(0.05)
        if i == 8:
            assert not accept_input(window, 3), (
                window.get_window().get_desktop(),
                window.get_mapped(),
                shell("xprop", "-id", wid, "_NET_WM_DESKTOP", "_NET_WM_STATE"),
                shell("wmctrl", "-lG"),
                shell("wmctrl", "-d"),
            )
        assert focus() == before, (focus(), before)
    assert window.get_accept_focus()
    assert (
        window.get_focus() == display
        and not display.get_read_only()
        and display.get_can_focus()
    )
    assert "_NET_WM_STATE_FULLSCREEN" in shell("xprop", "-id", wid, "_NET_WM_STATE")
    assert window.get_window().get_desktop() == 3
    print("Fullscreen map preserved workspace, focus and keyboard support", wid)
    window.destroy()
    spin(0.15)
other.destroy()
