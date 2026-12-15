"""Desktop behavior at small and odd sizes and representative terminal samples."""

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parents[1] / "modules/monitoring"
sys.path[:0] = [str(BASE), str(BASE / "right")]
from agent_activity import read_row
from desktop import apps
from layout import positions, target_frames
from observer import draw_runtime, draw_cluster
from terminal_view import fit, Screen


class ObserverTests(unittest.TestCase):
    def test_left_rail_and_workspace_geometry(self):
        for width, height in (
            (636, 572),
            (679, 549),
            (956, 773),
            (956, 860),
            (1276, 1148),
            (1940, 1040),
        ):
            for role in ("left", "right"):
                plan = positions(role, width, height)
                for title, expected in target_frames(
                    role, (0, 0, width, height)
                ).items():
                    self.assertEqual(plan[title], (0, *expected))
                for first, a in plan.items():
                    self.assertLessEqual(a[1] + a[3], width)
                    self.assertLessEqual(a[2] + a[4], height)
                    for second, b in plan.items():
                        if a[0] != b[0] or first == second:
                            continue
                        self.assertTrue(
                            a[1] + a[3] <= b[1]
                            or b[1] + b[3] <= a[1]
                            or a[2] + a[4] <= b[2]
                            or b[2] + b[4] <= a[2],
                            f"{first} / {second}",
                        )

    def test_owned_apps_and_role_specific_supervision(self):
        self.assertIn("Deck controls", apps("left"))
        self.assertNotIn("STRIX OBSERVE", apps("left"))
        self.assertEqual(list(apps("kiosk")), ["Kiosk"])
        panels = [
            apps("right")[title]()[-1]
            for title in ("Resources", "Repositories and Actions", "Engineering KPIs")
        ]
        self.assertEqual(len(set(panels)), 3)
        with self.assertRaises(ValueError):
            apps("host")

    def test_local_usage_only_projects_allowlisted_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture-test.jsonl"
            payload = {
                "type": "token_count",
                "private": "PRIVATE",
                "info": {"last_token_usage": {"input_tokens": 12, "output_tokens": 4}},
            }
            event = {
                "timestamp": "2026-12-12T14:04:10+04:00",
                "type": "event_msg",
                "payload": payload,
            }
            path.write_text(json.dumps(event) + "\n{")
            value = read_row(path)
            self.assertEqual(
                (value["utc"], value["source"], value["in"], value["out"]),
                ("12-12 10:04", "Timer", 12, 4),
            )
            self.assertNotIn("PRIVATE", str(value))

    def test_narrow_terminal_has_no_wrap_and_distinct_unavailable(self):
        runtime = dict(
            docker=["stean-sample"],
            podman=None,
            user={},
            slots={},
            vms=2,
            host=None,
            updated="00:00:01 UTC",
        )
        kube = dict(
            node="right Ready control-plane 6d",
            pods=[("runner-observer-fixture", "1/1", "Running")],
            services={},
            usage={"memory": 55, "availableMiB": 425},
        )
        for width in (30, 38, 57, 68):
            for draw, sample, expected in (
                (draw_runtime, runtime, "stean-sample"),
                (draw_cluster, kube, "Ready"),
            ):
                view = Screen(width, 22)
                draw(view, sample)
                texts = [re.sub(r"\x1b\[[0-9;]*m", "", text) for text in view.rows]
                self.assertIn(expected, "".join(texts))
                self.assertTrue(all(len(line) < width for line in texts), texts)
        self.assertNotIn("\x1b", fit("\x1b[0;1mhello", 20))
