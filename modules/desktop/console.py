"""Open the VM display on the host desktop via its private Unix socket."""

from pathlib import Path
import socket
import sys
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkVnc", "2.0")
from gi.repository import Gtk, GtkVnc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import STATE


def main():
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(STATE / "viewer/display.sock"))
    window = Gtk.Window(title="Stean Deck · Workstation")
    window.set_focus_on_map(False)
    display = GtkVnc.Display()
    display.set_scaling(True)
    if hasattr(display, "set_allow_resize"):
        display.set_allow_resize(True)
    display.set_keyboard_grab(True)
    window.set_default_size(1160, 760)
    window.add(display)
    window.connect("destroy", Gtk.main_quit)
    display.connect("vnc-disconnected", lambda *_: window.destroy())
    display.set_force_size(False)
    window.realize()
    gdk_window = window.get_window()
    if hasattr(gdk_window, "move_to_desktop"):
        gdk_window.move_to_desktop(3)
    window.show_all()
    display.open_fd(client.detach())
    Gtk.main()


if __name__ == "__main__":
    main()
