"""Xfce's hidden bottom panel can become visible after the screen grows."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/viewer"))
import edge_panels as panels


class Panels(unittest.TestCase):
    def test_no_churn_for_autohide_trigger_or_intentionally_open_edge(self):
        for y, h in ((0, 26), (769, 3), (724, 48), (-29, 26), (842, 48)):
            row = f"0x20  -1 326  {y} 304 {h}   guest xfce4-panel"
            self.assertIsNone(panels.misplaced([row], 772))
        self.assertIsNone(
            panels.misplaced(["0x20 0 326 642 304 48 guest xfce4-panel"], 772)
        )

    def test_only_repair_persistent_overlay_once(self):
        row = ["0x20 -1 166 642 304 48 guest xfce4-panel"]
        guard = panels.PanelGuard()
        with patch.object(panels, "reanchor") as reanchor:
            guard.check(row, 772)
            guard.check([], 772)
            guard.check(row, 772)
            reanchor.assert_not_called()
            for _ in range(5):
                guard.check(row, 772)
            reanchor.assert_called_once_with()
            for _ in range(3):
                guard.check(row, 1148)
            self.assertEqual(reanchor.call_count, 2)

    def test_stale_three_pixel_pointer_strips_repaired_after_two_frames(self):
        guard = panels.PanelGuard()
        rows = [
            "0xaa -1 0 -29 956 26 host xfce4-panel",
            "0xab -1 0 0 636 3 host xfce4-panel",
            "0xac -1 326 842 304 48 host xfce4-panel",
            "0xad -1 326 629 304 3 host xfce4-panel",
            "0xbb -1 41 10 10 3 host xfce4-panel",
        ]
        with patch.object(panels.subprocess, "run") as run:
            guard.check(rows, 772, 956)
            run.assert_not_called()
            guard.check(rows, 772, 956)
            self.assertEqual(
                {tuple(c.args[0]) for c in run.call_args_list},
                {
                    ("xdotool", "windowmove", "0xad", "326", "769"),
                    ("xdotool", "windowsize", "0xab", "956", "3"),
                },
            )
            settled = [
                line.replace("636 3", "956 3").replace("629", "769") for line in rows
            ]
            guard.check(settled, 772, 956)
            guard.check(settled, 772, 956)
            self.assertEqual(run.call_count, 2)

    def test_missing_panel_only_restarts_on_the_correct_unowned_session_bus(self):
        guard = panels.PanelGuard()
        with (
            patch.object(panels.subprocess, "check_output") as bus,
            patch.object(panels.subprocess, "Popen") as start,
        ):
            guard.ensure_panel([], 0)
            guard.ensure_panel([], 4)
            bus.assert_not_called()
            bus.return_value = "boolean true"
            guard.ensure_panel([], 5)
            start.assert_not_called()
            self.assertIn("string:org.xfce.Panel", bus.call_args.args[0])
            bus.return_value = "boolean false"
            guard.ensure_panel([], 19)
            start.assert_not_called()
            guard.ensure_panel([], 20)
            start.assert_called_once()
            start.return_value.poll.return_value = None
            guard.ensure_panel([], 48)
            guard.ensure_panel(["0x01 -1 0 -29 956 26 right xfce4-panel"], 49)
            guard.ensure_panel([], 80)
            self.assertEqual(start.call_count, 1)
            start.return_value.poll.return_value = 1
            guard.ensure_panel([], 86)
            self.assertEqual(start.call_count, 2)
            bus.side_effect = OSError
            guard.ensure_panel([], 106)
            self.assertEqual(start.call_count, 2)

    def test_never_reconfigure_a_nonstandard_dock(self):
        with (
            patch(
                "edge_panels.subprocess.check_output",
                side_effect=["p=3;", "p=10;", "1"],
            ),
            patch("edge_panels.subprocess.run") as command,
        ):
            panels.reanchor()
            panels.reanchor()
            command.assert_not_called()
