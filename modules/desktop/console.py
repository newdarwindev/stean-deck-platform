"""Open the VM display on the Bazzite desktop via its private Unix socket."""

import argparse
from pathlib import Path
import socket
import sys
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkVnc", "2.0")
from gi.repository import Gtk, GtkVnc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE


def fullscreen_on_secondary_monitor(window):
    display = window.get_display()
    # GTK 3 on Wayland may report no primary monitor.
    primary = display.get_primary_monitor() or display.get_monitor_at_point(0, 0)
    for index in range(display.get_n_monitors()):
        if display.get_monitor(index) != primary:
            window.fullscreen_on_monitor(window.get_screen(), index)
            return
    window.fullscreen()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "role", nargs="?", default="viewer", choices=("viewer", "left", "right")
    )
    parser.add_argument(
        "--shared", action="store_true", help="Allow a second private viewer"
    )
    args = parser.parse_args()
    role = args.role
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(STATE / role / "display.sock"))
    window = Gtk.Window(
        title="Stean Deck · "
        + ("Workstation" if role == "viewer" else role.title() + " Console")
    )
    display = GtkVnc.Display()
    display.set_shared_flag(args.shared)
    display.set_scaling(True)
    display.set_keyboard_grab(True)
    display.set_force_size(False)
    window.add(display)
    window.connect("destroy", Gtk.main_quit)
    display.connect("vnc-disconnected", lambda *_: window.destroy())
    if role == "viewer" and PROFILE.get("host", {}).get("os") == "kali":
        window.set_focus_on_map(False)
        window.set_default_size(1160, 760)
        window.realize()
        gdk_window = window.get_window()
        if hasattr(gdk_window, "move_to_desktop"):
            gdk_window.move_to_desktop(PROFILE["host"]["workspace"])
        fullscreen_on_secondary_monitor(window)
    elif role == "viewer":
        fullscreen_on_secondary_monitor(window)
    else:
        window.set_default_size(1200, 750)
    window.show_all()
    display.open_fd(client.detach())
    Gtk.main()


if __name__ == "__main__":
    main()
