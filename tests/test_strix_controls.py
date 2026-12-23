"""Exercise the local launcher hook and GTK layout without touching a live session."""

import importlib.util
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

THEME = Path(__file__).resolve().parents[1] / "modules/desktop/strix"


class StrixControls(unittest.TestCase):
    @unittest.skipUnless(shutil.which("patch"), "requires patch")
    def test_only_local_launcher_uses_theme(self):
        with tempfile.TemporaryDirectory() as directory:
            launcher = Path(directory) / "stean-workspace-controls"
            launcher.write_text(
                "win.connect('destroy',restore)\n"
                "win.show_all();refresh()\n"
                "GLib.timeout_add(100,place)\n"
            )
            subprocess.run(
                ["patch", "--silent", "--batch", "--fuzz=0", str(launcher)],
                input=(THEME / "stean-workspace-controls.patch").read_bytes(),
                check=True,
            )
            names = "win restore refresh GLib place MONITOR row1 row2 banner stats net guests vol"
            for display, remote, enabled in (
                (":0", "", True),
                (":0.0", "", True),
                (":10", "", False),
                (":0", "1", False),
                ("localhost:11.0", "", False),
            ):
                theme = Mock()
                inputs = {key: Mock() for key in names.split()}
                with (
                    self.subTest(display=display, remote=remote),
                    patch.dict(sys.modules, stean_controls_theme=theme),
                    patch.dict(os.environ, DISPLAY=display, XRDP_SESSION=remote),
                ):
                    runpy.run_path(str(launcher), init_globals=dict(inputs, os=os))
                    self.assertEqual(theme.apply.call_count, int(enabled))
                    inputs["refresh"].assert_called_once()
                    inputs["win"].show_all.assert_called_once()

    @unittest.skipUnless(
        all(shutil.which(tool) for tool in ("xvfb-run", "Xvfb", "xauth"))
        and importlib.util.find_spec("gi"),
        "requires virtual X11 and PyGObject",
    )
    def test_render_on_private_display(self):
        result = subprocess.run(
            ["xvfb-run", "-a", sys.executable, "-B", __file__, "--render"],
            env=dict(os.environ, GDK_BACKEND="x11", NO_AT_BRIDGE="1"),
            check=False,
            timeout=30,
        )
        if result.returncode == 77:
            self.skipTest("requires GTK 3")
        result.check_returncode()


def render():
    import gi

    try:
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
    except ValueError:
        sys.exit(77)
    from gi.repository import Gdk, Gtk

    sys.path.insert(0, str(THEME))
    from stean_controls_theme import apply

    def walk(widget):
        yield widget
        if isinstance(widget, Gtk.Container):
            for child in widget.get_children():
                yield from walk(child)

    def texts():
        return [w.get_text() for w in walk(window) if isinstance(w, Gtk.Label)]

    for monitor in (True, False):
        window = Gtk.Window()
        window.set_accept_focus(False)
        window.set_decorated(False)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        window.add(outer)
        stats, net, guests, volume, banner = [Gtk.Label() for _ in range(5)]
        actions, audio = Gtk.Box(), Gtk.Box()
        for child in (stats, net, guests, volume, actions, audio, banner):
            outer.add(child)
        clicked = []
        for index in range(6):
            button = Gtk.Button(label=str(index))
            button.connect("clicked", lambda _, i, seen=clicked: seen.append(i), index)
            (actions if index < 3 else audio).add(button)

        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-xft-rgba", "bgr")
        with patch.object(Gdk.Screen, "is_composited", return_value=monitor):
            apply(window, monitor, actions, audio, banner, stats, net, guests, volume)
        assert settings.get_property("gtk-xft-rgba") == "none"
        window.show_all()
        host = (
            "GUEST SERVICES (service state, not readiness)\n"
            "Viewer ACTIVE Left FAILED Right UNKNOWN Kiosk ACTIVE\n"
            "Workspace DEACTIVATING Switch ACTIVE Capacity ACTIVE "
        )
        history = "\nLast acceptance receipt: 2000-01-02 (historical)"
        stats.set_text(
            host + "sample fresh Root 22.4 GiB / Data unknown\n"
            "Thin 101.3 GiB / GPU 14% 58 C\nCapacity guard URGENT" + history
        )
        net.set_text("SSH ACTIVE / RDP INACTIVE / Display ON / Viewer MINIMIZED")
        guests.set_text(
            "EXTERNAL GUEST ACTIVITY / TURN STATE NOT MEASURED\n"
            "Left · 1 Codex processes / Right · status unavailable\n"
            "Langfuse: readiness unverified / trace readback not verified"
        )
        volume.set_text(
            "Host output 46% · muted / External display brightness not controlled"
        )
        clock = window.get_frame_clock()
        handler = clock.connect("after-paint", lambda _: Gtk.main_quit())
        Gtk.main()
        clock.disconnect(handler)
        assert window.get_visual().get_depth() == 32
        background = Gdk.pixbuf_get_from_window(window.get_window(), 9, 45, 1, 1)
        alpha = background.get_pixels()[3]
        assert abs(alpha - (202 if monitor else 255)) <= 1, alpha
        assert not window.get_accept_focus()
        assert ("Workspace 05" if monitor else "Workspace 04") in texts()
        assert {
            "22.4",
            "—",
            "14",
            "58",
            "URGENT",
            "Deactivating",
            "Codex process",
            "Status unavailable",
            "2000-01-02",
            "Minimized",
        }.issubset(texts())
        assert any("Failed" in text for text in texts())
        meter = next(w for w in walk(window) if isinstance(w, Gtk.ProgressBar))
        assert meter.get_fraction() == 0.46
        assert meter.get_style_context().has_class("muted-output")
        for button in (w for w in walk(window) if isinstance(w, Gtk.Button)):
            button.clicked()
        assert clicked == list(range(6))

        stats.set_text(host + "stale / unavailable" + history)
        guests.set_text(
            "EXTERNAL GUEST SAMPLE STALE OR UNAVAILABLE\nLeft unknown   /   Right unknown"
        )
        assert texts().count("Stale or unavailable") == 2
        assert not {"22.4", "Codex process", "URGENT"}.intersection(texts())
        stats.set_text("Unexpected · <b>verbatim</b>")
        assert stats.get_text() in texts()
        assert window.get_style_context().has_class("solid") == (not monitor)
        window.destroy()


if __name__ == "__main__":
    if "--render" in sys.argv:
        render()
    else:
        unittest.main()
