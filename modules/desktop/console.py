"""Open the VM display on the Bazzite desktop via its private Unix socket."""

from pathlib import Path
import socket
import sys
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkVnc", "2.0")
from gi.repository import Gtk, GtkVnc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import STATE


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
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(STATE / "viewer/display.sock"))
    window = Gtk.Window(title="Stean Deck · Workstation")
    display = GtkVnc.Display()
    display.set_scaling(True)
    display.set_keyboard_grab(True)
    window.add(display)
    window.connect("destroy", Gtk.main_quit)
    display.connect("vnc-disconnected", lambda *_: window.destroy())
    fullscreen_on_secondary_monitor(window)
    window.show_all()
    display.open_fd(client.detach())
    Gtk.main()


if __name__ == "__main__":
    main()
