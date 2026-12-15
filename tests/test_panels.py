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
