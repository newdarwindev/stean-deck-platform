"""Managed dashboard windows must leave stale shaded state before tiling."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/monitoring"))
import layout


class LayoutTests(unittest.TestCase):
    def test_managed_shaded_window_is_unshaded_then_retried(self):
        shaded = "_NET_WM_STATE(ATOM) = _NET_WM_STATE_SHADED"
        unshaded = "_NET_WM_STATE(ATOM) =\n"
        with patch.object(layout, "output", side_effect=(
            "_NET_FRAME_EXTENTS(CARDINAL) = 2, 2, 2, 2\n" + shaded,
            "_NET_FRAME_EXTENTS(CARDINAL) = 2, 2, 2, 2\n" + unshaded,
        )), patch.object(layout.subprocess, "run") as run:
            self.assertFalse(layout.place("0x123", (0, 0), (0, 12, 0, 612, 373)))
            self.assertEqual(
                run.call_args.args[0],
                ["wmctrl", "-ir", "0x123", "-b", "remove,shaded"],
            )
            self.assertTrue(layout.place("0x123", (0, 0), (0, 12, 0, 612, 373)))
            self.assertEqual(
                run.call_args.args[0],
                ["wmctrl", "-ir", "0x123", "-e", "0,12,0,608,369"],
            )


if __name__ == "__main__":
    unittest.main()
