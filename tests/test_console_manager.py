"""Console monitoring survives a transiently slow X11 geometry query."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/monitoring"))
import console


class ConsoleManagerTests(unittest.TestCase):
    def test_display_query_timeout_is_retried_on_the_next_loop(self):
        expected = (0, 0, 1280, 800)
        with patch.object(
            console,
            "display_area",
            side_effect=[console.subprocess.TimeoutExpired("xrandr", 4), expected],
        ) as query:
            self.assertIsNone(console.current_area())
            self.assertEqual(console.current_area(), expected)
        self.assertEqual(query.call_count, 2)

    def test_missing_display_command_is_treated_as_transient(self):
        with patch.object(console, "display_area", side_effect=FileNotFoundError):
            self.assertIsNone(console.current_area())


if __name__ == "__main__":
    unittest.main()
