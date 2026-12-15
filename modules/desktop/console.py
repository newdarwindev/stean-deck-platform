"""Open the VM display on the host desktop via its private Unix socket."""

import argparse
from pathlib import Path
import socket
import sys
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkVnc", "2.0")
from gi.repository import Gtk, GtkVnc, GLib
from placement import fullscreen_on_secondary_monitor, before_mapping, accept_input

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE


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
    display.set_read_only(False)
    display.set_can_focus(True)
    display.set_focus_on_click(True)
    display.set_keyboard_grab(True)
    display.set_force_size(False)
    window.add(display)
    window.connect("destroy", Gtk.main_quit)
    display.connect("vnc-disconnected", lambda *_: window.destroy())
    if role == "viewer" and PROFILE.get("host", {}).get("os") == "kali":
        window.set_default_size(1160, 760)
        workspace = PROFILE["host"]["workspace"]
        before_mapping(window, workspace)
        fullscreen_on_secondary_monitor(window)
        GLib.timeout_add(450, accept_input, window, workspace)
    elif role == "viewer":
        fullscreen_on_secondary_monitor(window)
    else:
        window.set_default_size(1200, 750)
    window.show_all()
    window.set_focus(display)
    display.open_fd(client.detach())
    Gtk.main()


if __name__ == "__main__":
    main()
