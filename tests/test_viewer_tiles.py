"""A configure request is not proof that a resize took effect."""

import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/viewer"))
import viewer_tiles as tiles


class Geometry(unittest.TestCase):
    def test_retry_after_ignored_resize_and_no_queries_on_stable_frames(self):
        guard, tile = tiles.TileGuard(), Mock()
        wanted = tiles.targets(1920, 1080)
        rows = {"Left RDP": ("0xcc", "0", "4", "4", "956", "632")}
        wrong = (0, 0, 960, 636)
        with patch.object(
            tiles, "frame", side_effect=[wrong, wrong, (0, 0, 960, 777)]
        ) as frame:
            for now in (1, 1.2, 3, 5, 6, 22):
                guard.check(rows, wanted, now, tile)
        self.assertEqual(tile.call_count, 2)
        self.assertEqual(frame.call_count, 3)

    def test_actual_extents_and_asymmetric_splits(self):
        with patch.object(
            tiles,
            "query",
            side_effect=[
                "Absolute upper-left X: 684\nAbsolute upper-left Y: 3\nWidth: 679\nHeight: 548\n",
                "_NET_FRAME_EXTENTS(CARDINAL) = 2, 2, 3, 2",
            ],
        ):
            self.assertEqual(tiles.frame("0xcc"), tiles.targets(1365, 769)["Right RDP"])
        self.assertEqual(tiles.targets(1365, 769)["SSH Workbench"], (0, 553, 1365, 216))
