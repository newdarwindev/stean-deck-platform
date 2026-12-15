"""The actual X geometry gate must catch a single overrun and always restore."""

import unittest
from unittest.mock import Mock, patch

from display_check import compare, matrix, positions, RESIZE


class DisplayGate(unittest.TestCase):
    def test_narrow_controls_and_odd_desktop(self):
        for width, height, role, client in [
            (640, 576, "left", [636, 572]),
            (683, 553, "right", [678, 548]),
        ]:
            outer = {role.title() + " RDP": [0, 0, 0, width, height]}
            frames = {
                name: list(geometry)
                for name, geometry in positions(role, *client).items()
            }
            if role == "left":
                frames["Dashboard navigation"] = [2, 0, 0, 636, 40]
                self.assertEqual(frames["Deck controls"], [0, 499, 8, 129, 406])
            data = dict(screen=client, frames=frames, panels=[])
            self.assertEqual(compare(outer, role, data)["screen"], client)
            first = "Deck controls" if role == "left" else "STRIX OBSERVE"
            frames[first][3] += 1
            with self.assertRaisesRegex(ValueError, first):
                compare(outer, role, data)
            data["screen"] = [client[0] - 2, client[1]]
            with self.assertRaisesRegex(ValueError, "extent"):
                compare(outer, role, data)

    def test_failure_restores_even_a_nonstandard_resolution(self):
        guest = Mock(return_value="1600 900")
        with (
            patch("builtins.print"),
            patch("display_check.time.sleep"),
            patch("display_check.verify", side_effect=RuntimeError("failed frame")),
        ):
            with self.assertRaisesRegex(RuntimeError, "failed frame"):
                matrix(guest, None)
        self.assertEqual(
            guest.call_args_list[-2].args, ("viewer", f"{RESIZE} 1600 900")
        )
