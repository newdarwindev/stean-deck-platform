"""Native screenshot shortcuts and selection boundaries."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/viewer"))
import capture


class CaptureTest(unittest.TestCase):
    def test_all_six_missing_xfce_bindings_and_preserve_custom(self):
        existing = {
            "/commands/custom/Print": "xfce4-screenshooter",
            "/commands/custom/<Shift>Print": "xfce4-screenshooter -r",
        }
        actions = dict(capture.bindings(existing))
        self.assertEqual(len(actions), 6)
        self.assertTrue(
            actions["/commands/custom/<Primary><Alt>Print"].endswith(
                "window --clipboard"
            )
        )
        self.assertEqual(dict(capture.bindings(actions)), {})
        original = {"/commands/custom/Print": "another-tool"}
        self.assertNotIn("/commands/custom/Print", dict(capture.bindings(original)))

    def test_crop_works_in_either_direction_and_stays_inside_screen(self):
        for start, end in [((1, 9), (10, 22)), ((10, 9), (1, 22)), ((10, 22), (1, 9))]:
            self.assertEqual(capture.rectangle(start, end, 100, 100), (1, 9, 9, 13))
        self.assertEqual(
            capture.rectangle((-2, 1000), (9000, 4), 1365, 769), (0, 4, 1365, 765)
        )
        self.assertIsNone(capture.rectangle((1, 1), (1, 2), 100, 100))

    def test_private_manual_images_never_overwrite(self):
        with tempfile.TemporaryDirectory() as base:
            now = datetime.now(timezone.utc)
            file = capture.destination(Path(base), "left", now, b"a")
            with self.assertRaises(FileExistsError):
                capture.destination(Path(base), "left", now, b"b")
            self.assertEqual(file.read_bytes(), b"a")
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)
