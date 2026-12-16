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
from observer import (
    draw_docker,
    draw_podman,
    draw_cluster,
    draw_logs,
    runner_inventory,
    throughput,
)
import observe
import terminal_window
import journal_view
from unittest.mock import patch
from terminal_view import fit, Screen


class ObserverTests(unittest.TestCase):
    def test_compact_system_pane_includes_live_runner_repository_and_completion(self):
        with patch(
            "observer.run",
            side_effect=(
                "Slot 0  completed · success · Verify the job disk checksum",
                "stean/checks  0 PRs  0 issues\n1/1 repositories checked",
            ),
        ) as execute:
            self.assertEqual(
                runner_inventory(),
                {
                    "stean/checks": (
                        "completed · success · Verify the job disk checksum"
                    )
                },
            )
        self.assertEqual(
            execute.call_args_list[0].args[1],
            str(BASE.parent / "runner/view.py"),
        )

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

    def test_terminal_tracks_window_geometry_and_launcher_preferences(self):
        for name, command in (
            ("Codex Agents", "agents-terminal.sh"),
            ("STRIX OBSERVE", "observe.sh"),
        ):
            args = apps("right")[name]()
            self.assertTrue(args[1].endswith("/terminal_window.py"))
            self.assertEqual(args[-1], name)
            self.assertEqual(terminal_window.COMMANDS[name].name, command)
            with tempfile.TemporaryDirectory() as d:
                root = Path(d)
                launcher = root / terminal_window.LAUNCHERS[name]
                launcher.parent.mkdir(parents=True)
                launcher.write_text(
                    "x -fn 'xft:Demo:size=8' -bg '#000001' -fg '#AAaacc'"
                )
                self.assertEqual(
                    terminal_window.preferences(name, root),
                    ("Demo", 8, "000001", "AAaacc"),
                )
                launcher.write_text("x -fn 'xft:Changed:size=42'")
                with self.assertRaises(ValueError):
                    terminal_window.preferences(name, root)
        point = terminal_window.font_points
        self.assertEqual([point(8, w, 350) for w in (610, 928, 1248)], [7.5, 8.5, 10])
        self.assertEqual(point(9, 620, 120), 8)
        self.assertEqual(point(9, 920, 535, 1), point(8, 920, 535, 2))
        self.assertEqual(point(9, 1000, 120, -4), 7.5)
        self.assertEqual(point(9, 1600, 500, 50), 20)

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
            rows=[["stean-sample", "running", "Up 2m", "fixture"]],
            pods=None,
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
                (draw_docker, runtime, "stean-sample"),
                (draw_podman, runtime, "stean-sample"),
                (draw_cluster, kube, "Ready"),
            ):
                view = Screen(width, 22)
                draw(view, sample)
                texts = [re.sub(r"\x1b\[[0-9;]*m", "", text) for text in view.rows]
                self.assertIn(expected, "".join(texts))
                self.assertTrue(all(len(line) < width for line in texts), texts)
        self.assertNotIn("\x1b", fit("\x1b[0;1mhello", 20))

    def test_current_journal_never_scans_history(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            machine = "a" * 32
            current = root / machine
            current.mkdir()
            (current / "user-1001@archived.journal").touch()
            system = current / "system.journal"
            system.touch()
            self.assertEqual(
                journal_view.current_journal(machine, False, 0, [root]), system
            )
            with self.assertRaises(FileNotFoundError):
                journal_view.current_journal(machine, True, 1001, [root])
            user = current / "user-1001.journal"
            user.touch()
            self.assertEqual(
                journal_view.current_journal(machine, True, 1001, [root]), user
            )
            with self.assertRaises(ValueError):
                journal_view.current_journal("../", False, 0, [root])

    def test_journal_is_an_allowlist_including_user_events(self):
        record = dict(
            _SYSTEMD_UNIT="k3s.service",
            PRIORITY="4",
            MESSAGE="COMPACT compacted from 12 to 23 private",
            __REALTIME_TIMESTAMP=10000000,
        )
        projected = journal_view.project(record)
        self.assertEqual(projected[1:3], ["k3s", "WARN"])
        self.assertIn("12 → 23", projected[-1])
        self.assertNotIn("private", str(projected))
        self.assertIsNone(journal_view.project(record, True))
        record["_SYSTEMD_USER_UNIT"] = "stean-ui.service"
        self.assertEqual(journal_view.project(record, True)[1], "stean-ui")
        view = Screen(62, 2)
        draw_logs(view, [projected] * 25)
        self.assertEqual(len(view.rows), 2)
        self.assertIsNone(journal_view.project(dict(record, _SYSTEMD_UNIT="outside")))

    def test_observe_config_uses_only_readers_and_fails_on_unknown_layout(self):
        commands = "\n".join(
            ["    new-window -d -t =strix-observe: -n View /usr/bin/example"]
            * len(observe.READERS)
        )
        out = observe.adapt(commands)
        self.assertIn("--context local", out)
        self.assertIn("--readonly", out)
        self.assertNotIn("/usr/bin/example", out)
        self.assertEqual(sum(observe.SHAPE.values()), 13)
        for invalid in (
            "",
            commands + "\n    split-window -dv -t =strix-observe: /bin/sh",
            commands + "\n/home/standard/.config",
        ):
            with self.assertRaises(ValueError):
                observe.adapt(invalid)
        self.assertFalse(
            observe.legacy([("Overview", "%1", "bash", "shell")], "a" * 64, "0")
        )

    def test_block_delta_advances_only_on_data_refresh(self):
        with (
            patch(
                "observer.block_io",
                side_effect=[(10, {"vda": (10, 25)}), (15, {"vda": (30, 75)})],
            ),
            patch.object(throughput, "last", None, create=True),
        ):
            self.assertEqual(throughput(), {})
            self.assertEqual(throughput(), {"vda": [2, 5]})
