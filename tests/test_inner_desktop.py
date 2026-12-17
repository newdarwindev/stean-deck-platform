"""Lock reference frame dimensions and the observation table's derived fields."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / "modules/monitoring"
sys.path[:0] = [str(ROOT), str(ROOT / "left")]
from browser import browser_frames, uses_native_browser_manager
from layout import target_frames
from observation_model import COLUMNS, cells, index


class BrowserSessionClassification(unittest.TestCase):
    def test_portable_local_console_on_a_retained_guest(self):
        home = Path("/home/operator")
        self.assertFalse(uses_native_browser_manager(
            True, home, {"DISPLAY": ":0.0", "XDG_CONFIG_HOME": str(home / ".config/stean-console")}
        ))
        self.assertTrue(uses_native_browser_manager(
            True, home, {"DISPLAY": ":10.0", "XDG_CONFIG_HOME": str(home / ".config")}
        ))
        self.assertTrue(uses_native_browser_manager(
            True, home, {"DISPLAY": ":10.0"}
        ))
        self.assertFalse(uses_native_browser_manager(False, home, {"DISPLAY": ":0"}))


class InnerDesktop(unittest.TestCase):
    def test_right_reference_and_left_rounding(self):
        self.assertEqual(
            target_frames("right", (0, 0, 960, 864)),
            {"STRIX OBSERVE": (12, 0, 936, 570), "Codex Agents": (12, 582, 936, 270)},
        )
        frames = target_frames("left", (5, 3, 957, 861))
        self.assertEqual(frames["Codex Agents"], (29, 651, 909, 189))
        self.assertEqual(frames["Langfuse Monitor"][:3], (13, 11, 727))

    def test_browser_tile_uses_both_dimensions_and_origin(self):
        self.assertEqual(
            browser_frames((10, 5, 956, 860)),
            [
                (22, 17, 503, 836),
                (541, 17, 413, 836),
            ],
        )
        top, bottom = browser_frames((0, 0, 320, 861))
        self.assertEqual(top[:3], (12, 12, 296))
        self.assertEqual(bottom[1], top[1] + top[3] + 16)

    def test_derived_columns_decode_wire_metadata_and_link_tools(self):
        row = {
            "id": "root",
            "traceId": "x",
            "startTime": "2026-11-21T16:30:00+04:00",
            "input": '[{"role":"user","content":"Read file"}]',
            "metadata": '{"attributes.host.name":"left","codex.session_turns":3,'
            '"codex.session_input_tokens":120,"codex.step_index":2}',
        }
        tool = {
            "id": "tool",
            "parentObservationId": "root",
            "traceId": "x",
            "type": "TOOL",
            "name": "read",
            "output": "contents",
        }
        result = dict(
            zip((key for key, _, _ in COLUMNS), cells(row, index([row, tool])))
        )
        self.assertEqual(result["startTime"], "2026-11-21 12:30:00")
        self.assertEqual(result["@user_message"], "Read file")
        self.assertEqual(result["@host"], "left")
        self.assertEqual(result["@turns"], "3")
        self.assertEqual(result["@input"], "120")
        self.assertEqual(result["@codex_context"], "Step 2")
        self.assertIn("read", result["@tool_calls"])
        self.assertIn("contents", result["@tool_results"])
