"""Viewer and guest focus geometry. The selected host follows the pane, not the slot."""

from pathlib import Path
import subprocess
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/viewer"))
from focus_frames import SHELL, rings, outline, GuestFocus, theme_command, segments
from tones import ACCENT, BORDER, THEME, REST, set_focus
from header import window_style

ROWS = "left 0 0 0 105 212\nright 1 0 106 106 212"


class Focus(unittest.TestCase):
    def test_independent_applications_and_fade_when_focus_leaves_the_workbench(self):
        for role in ("left", "right"):
            for focused in (True, False):
                expected = (ACCENT if focused else BORDER)[role]
                self.assertEqual(
                    rings(role.title() + " RDP", 683, focused, ROWS),
                    [(0, 683, expected)],
                )
        self.assertEqual(
            rings(SHELL, 1920, True, ROWS),
            [(0, 952, BORDER["left"]), (952, 968, ACCENT["right"])],
        )
        self.assertEqual(
            [s[2] for s in rings(SHELL, 1920, False, ROWS)],
            [BORDER["left"], BORDER["right"]],
        )

    def test_split_cell_padding_odd_sizes_and_zoom(self):
        for w in (1280, 1365, 1920, 2560):
            rows = "right 1 0 0 89 178\nleft 0 0 90 88 178"
            first, second = rings(SHELL, w, True, rows)
            self.assertEqual(first[1], second[0])
            self.assertEqual(first[1] + second[1], w)
            self.assertEqual(first[2], ACCENT["right"])
        self.assertEqual(segments(1920, ROWS, 8, 11)[1][0], 855)
        self.assertEqual(
            rings(SHELL, 1365, True, "left 0 1 0 92 172\nright 1 1 0 172 172"),
            [(0, 1365, ACCENT["right"])],
        )
        self.assertEqual(segments(1365, "left 0 0 0 59 101\nright 1 0 0 101 101"), [])
        self.assertEqual(segments(1365, "other 0 0 0 30 30"), [])

    def test_no_input_or_text_under_shared_divider(self):
        self.assertEqual(
            outline(683, 553),
            [(0, 0, 683, 2), (0, 2, 2, 549), (681, 2, 2, 549), (0, 551, 683, 2)],
        )
        self.assertEqual(outline(683, 216, True, False, 22)[2], (681, 2, 2, 190))
        self.assertEqual(outline(682, 216, False, True, 22)[1], (0, 2, 2, 190))

    def test_only_paired_hosts_rapid_events_coalesce_and_no_idle_polls(self):
        with self.assertRaises(ValueError):
            theme_command("viewer", True)
        glib = Mock()
        relay = GuestFocus(glib)
        rows = {"Left RDP": ["0x1"], "Right RDP": ["0x4"]}
        with patch.object(subprocess, "Popen") as popen:
            proc = popen.return_value
            proc.poll.return_value = None
            relay.update(rows, 1)
            relay.update(rows, 4)
            relay.update(rows, 1)
            self.assertEqual(popen.call_count, 2)
            self.assertTrue(popen.call_args_list[0].args[0][-1].endswith(" selected"))
            self.assertTrue(popen.call_args_list[1].args[0][-1].endswith(" quiet"))
            proc.poll.return_value = 0
            self.assertFalse(relay.tick())
            for _ in range(10):
                relay.update(rows, 1)
            self.assertEqual(popen.call_count, 2)
            relay.update(rows, 0)
            self.assertEqual(popen.call_count, 3)
            self.assertTrue(popen.call_args.args[0][-1].endswith(" quiet"))

    def test_reapplying_lima_preferences_preserves_quiet_guest_and_skips_missing_dpms(
        self,
    ):
        # Exercise the real order of the shell script, including the pinned
        # upstream program's deliberate selection of its own theme.
        source = (
            Path(__file__).resolve().parents[1]
            / "modules/desktop/viewer/desktop-preferences"
        )
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            (home / ".persistent-workstation").touch()
            upstream = home / "packaged/lima-remote-desktop/desktop-preferences.sh"
            upstream.parent.mkdir(parents=True)
            upstream.write_text('echo "Lima Dark" > "$HOME/theme"')
            for theme in [THEME, REST]:
                dest = home / ".themes" / theme / "xfwm4"
                dest.mkdir(parents=True)
                (dest / ".stean").touch()
            body = (
                source.read_text()
                .replace("/opt/stean", d)
                .replace("/run/user/$(id -u)", d)
            )
            commands = r"""
hostname() { echo left; }
xset() {
    case "$1" in
        q) echo "Server does not have the DPMS Extension" ;;
        -dpms) exit 20 ;;
    esac
}
flock() { :; }
python3() { if [[ "$*" == *"tones.py panel" ]]; then echo 'Stean Monitor'; fi; }
xfconf-query() {
    if [[ "$*" == *"/general/theme"* ]]; then
        if [[ "$*" == *" -s "* ]]; then
            printf '%s' "${!#}" > "$HOME/theme"
        else
            cat "$HOME/theme"
        fi
    fi
}
"""
            for before in (REST, THEME):
                (home / "theme").write_text(before)
                subprocess.run(
                    ["bash", "-c", commands + body],
                    env=dict(os.environ, HOME=d),
                    check=True,
                    capture_output=True,
                )
                self.assertEqual((home / "theme").read_text(), before)

    def test_only_xrdp_bus_may_recolour_the_managed_theme(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(Path, "home", return_value=Path(folder)),
            patch.object(
                Path,
                "read_text",
                return_value="DISPLAY=:10\nDBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/private\n",
            ),
            patch.object(subprocess, "check_output", return_value=THEME + "\n") as read,
            patch.object(subprocess, "run") as change,
        ):
            marker = Path(folder) / ".themes" / REST / "xfwm4/.stean"
            marker.parent.mkdir(parents=True)
            marker.touch()
            set_focus(False)
            self.assertEqual(
                change.call_args.kwargs["env"]["DBUS_SESSION_BUS_ADDRESS"],
                "unix:path=/tmp/private",
            )
            self.assertEqual(change.call_args.args[0][-1], REST)
            read.return_value = "custom"
            set_focus(False)
            change.assert_called_once()
        style = window_style()
        for role in ("left", "right"):
            self.assertIn(BORDER[role], style["pane-border-style"])
            self.assertIn(ACCENT[role], style["pane-active-border-style"])
