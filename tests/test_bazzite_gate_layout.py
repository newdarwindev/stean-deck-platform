import importlib.util
from pathlib import Path
import unittest


GATE_PATH = Path(__file__).with_name("bazzite_gate.py")
SPEC = importlib.util.spec_from_file_location("bazzite_gate", GATE_PATH)
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


class BazziteGateLayout(unittest.TestCase):
    def test_physical_deck_layout(self):
        self.assertEqual(
            GATE.expected_viewer_frames(1280, 800),
            {
                "Left RDP": [0, 0, 640, 576],
                "Right RDP": [640, 0, 640, 576],
                "SSH Workbench": [0, 576, 1280, 224],
            },
        )

    def test_odd_dimensions_cover_the_whole_display(self):
        frames = GATE.expected_viewer_frames(1921, 1201)
        self.assertEqual(frames["Left RDP"], [0, 0, 960, 864])
        self.assertEqual(frames["Right RDP"], [960, 0, 961, 864])
        self.assertEqual(frames["SSH Workbench"], [0, 864, 1921, 337])

    def test_nonpositive_dimensions_are_rejected(self):
        for dimensions in ((0, 800), (1280, 0), (-1, 800)):
            with self.subTest(dimensions=dimensions):
                with self.assertRaises(ValueError):
                    GATE.expected_viewer_frames(*dimensions)


if __name__ == "__main__":
    unittest.main()
