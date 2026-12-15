"""Exercise alert boundaries, privacy projection and log generation recovery."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "modules/monitoring/system")
)
from archive import cycle
from modules.monitoring.system.health import claim, project
from smart import normalize, status, update
from storage import update_latches


class HealthMonitor(unittest.TestCase):
    def test_latches_hold_at_equality_and_require_continuous_recovery(self):
        state = {}
        self.assertEqual(update_latches(state, 90, 0, 90, 85), ["warning"])
        self.assertEqual(update_latches(state, 85, 5, 90, 85), ["urgent"])
        for sample in range(10, 310, 5):
            self.assertEqual(update_latches(state, 100, sample, 90, 85), [])
        self.assertEqual(update_latches(state, 90, 310, 90, 85), ["urgent rearmed"])
        self.assertIsNone(state["warning"]["aboveSince"])
        self.assertEqual(update_latches(state, 100, 600, 90, 85), [])
        self.assertTrue(state["warning"]["active"])
        for sample in range(605, 900, 5):
            self.assertEqual(update_latches(state, 100, sample, 90, 85), [])
        self.assertEqual(update_latches(state, 100, 900, 90, 85), ["warning rearmed"])

    def test_smart_history_temperature_cooldown_and_staleness(self):
        hot = normalize(
            "vdx", {"temperature": {"current": 70}, "serial_number": "PRIVATE"}
        )
        critical = normalize("vdx", {"smart_status": {"passed": False}})
        missing = normalize("vdy", {})
        cool = normalize("vdx", {"temperature": {"current": 60}})
        self.assertEqual(
            [hot["status"], critical["status"], missing["status"]],
            ["hot", "critical", "unavailable"],
        )
        self.assertNotIn("PRIVATE", str(hot))
        state, events = update({}, [hot], 0)
        self.assertEqual(events, ["vdx hot"])
        state, events = update(state, [cool], 60)
        self.assertEqual(events, ["vdx recovered"])
        state, events = update(state, [hot], 120)
        self.assertEqual(events, [])
        self.assertTrue(status(state, 300)["stale"])
        state, events = update(state, [hot], 3600)
        self.assertEqual(events, ["vdx hot"])
        state, _ = update(state, [missing], 90001)
        self.assertEqual(len(state["history"]), 1)

    def test_report_projects_only_public_health_fields(self):
        row = project(
            {
                "metadata": {"name": "node", "annotations": {"password": "PRIVATE"}},
                "spec": {"password": "PRIVATE"},
                "status": {
                    "conditions": [
                        {"type": "Ready", "status": "True", "message": "PRIVATE"}
                    ]
                },
            }
        )
        self.assertEqual(row, {"name": "node", "ready": True, "phase": None})
        c = claim(
            {
                "metadata": {"name": "a"},
                "spec": {
                    "volumeName": "pv",
                    "resources": {"requests": {"storage": "2Gi"}},
                },
            },
            {"pv": "/private"},
            Path("/var/lib/volumes"),
        )
        self.assertEqual(c["requestedStorage"], "2Gi")
        self.assertIsNone(c["measuredUsedBytes"])

    def test_archive_preserves_renamed_inode_tail_and_copy_truncation(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "pods"
            active = source / "pod" / "container" / "0.log"
            active.parent.mkdir(parents=True)
            dest = root / "archive"
            dest.mkdir()
            active.write_bytes(b"before\n")
            cycle(source, dest)
            rotated = active.with_suffix(".log.1")
            active.rename(rotated)
            with rotated.open("ab") as stream:
                stream.write(b"tail\n")
            rotated.unlink()
            active.write_bytes(b"after rotation\n")
            cycle(source, dest)
            active.write_bytes(b"after copytruncate replaced the whole file\n")
            cycle(source, dest)
            cycle(source, dest)
            self.assertEqual(
                [path.read_bytes() for path in sorted(dest.glob("*/*.log"))],
                [
                    b"before\ntail\n",
                    b"after rotation\n",
                    b"after copytruncate replaced the whole file\n",
                ],
            )

    def test_large_active_log_retains_its_latest_segments(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "daemon"
            source.mkdir()
            active = source / "containerd.log"
            dest = root / "archive"
            dest.mkdir()
            active.write_bytes(b"0123456789abcdefghijklmnopqrstuv")
            with patch("archive.PER_GENERATION", 4), patch("archive.GENERATIONS", 3):
                cycle(source, dest, filename=active.name)
                with active.open("ab") as stream:
                    stream.write(b"wxyz")
                cycle(source, dest, filename=active.name)
            self.assertEqual(
                b"".join(path.read_bytes() for path in sorted(dest.glob("*/*.log"))),
                b"opqrstuvwxyz",
            )
