"""Open the VM display on the host desktop via its private Unix socket."""

import argparse
from pathlib import Path
import os
import socket
import sys
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkVnc", "2.0")
from gi.repository import Gdk, Gtk, GtkVnc, GLib
from placement import (
    configure_display,
    install_workspace_media_keys,
    fullscreen_on_secondary_monitor,
    before_mapping,
    accept_input,
    PortableSize,
)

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
    configure_display(display, args.shared)
    window.add(display)
    window.connect("destroy", Gtk.main_quit)
    display.connect("vnc-disconnected", lambda *_: window.destroy())
    if role == "viewer" and PROFILE.get("host", {}).get("os") == "kali":
        window.set_default_size(1160, 760)
        workspace = PROFILE["host"]["workspace"]
        install_workspace_media_keys(
            display,
            GLib.idle_add,
            Gdk.KEY_AudioPrev,
            Gdk.KEY_AudioNext,
            workspace,
        )
        before_mapping(window, workspace)
        fullscreen_on_secondary_monitor(window)
        GLib.timeout_add(450, accept_input, window, workspace)
    elif role == "viewer":
        fullscreen_on_secondary_monitor(window)
        if (STATE / "cache/workstation-images/manifest.json").is_file():
            from media import playback
            from guest import ssh_command

            playback.start(Path(os.environ["XDG_RUNTIME_DIR"]), STATE, PROFILE)
            size = PortableSize(ssh_command, PROFILE["roles"]["viewer"]["ssh"])
            window.connect("size-allocate", size.allocate)
            GLib.timeout_add(500, size.sync)
    else:
        window.set_default_size(1200, 750)
    if role == "viewer" and PROFILE.get("controller") in {"steam", "gamecube"}:
        from pad_input import Controller
        from guest import ssh_command

        Controller(
            window,
            GLib,
            ssh_command(
                PROFILE["roles"]["viewer"]["ssh"],
                "exec /usr/bin/python3 -B /opt/stean/modules/desktop/viewer/controller_input.py",
                keepalive=True,
            ),
            edition=PROFILE["controller"],
        )
    window.show_all()
    window.set_focus(display)
    display.open_fd(client.detach())
    Gtk.main()


if __name__ == "__main__":
    main()
