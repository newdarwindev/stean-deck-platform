"""Single guest sampler, narrow projections and expiry."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1] / "modules"
sys.path[:0] = [
    str(ROOT / "desktop/target"),
    str(ROOT / "desktop/viewer"),
    str(ROOT / "monitoring/right"),
]
import metrics
import workbench_monitor as monitor

TABLE = """Node right <none> True <none> <none> <none>
Pod runner-observer-fixture-86d9565794-mqs8z Running True true fixture <none>
Pod metrics-server-6dc596dfb8-9gbzt Running False false metrics-server <none>
Pod old Succeeded False false hook <none>
Pod archive-init-abc Failed False false archive <none>
Pod error Running False true,false reader,web CrashLoopBackOff
"""


class SharedMetricsTests(unittest.TestCase):
    def test_one_request_and_bounded_projection(self):
        with patch("metrics.run", return_value=TABLE) as run:
            node, rows = metrics.cluster()
            run.assert_called_once()
            self.assertIn("nodes,pods", run.call_args.args)
            self.assertEqual(node, "right Ready")
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows[2], ["error", "1/2", "CrashLoopBackOff"])
            self.assertEqual(rows[0], ["runner-observer-fixture", "1/1", "Running"])
            self.assertEqual(list(map(metrics.is_ready, rows)), [True, False, False])
        with patch("metrics.run", return_value=None):
            self.assertEqual(metrics.cluster(), (None, []))
            self.assertIsNone(metrics.engine("podman"))
        with patch(
            "metrics.run",
            return_value=TABLE + "Node left <none> False <none> <none> <none>",
        ):
            with self.assertRaises(ValueError):
                metrics.cluster()

    def test_cache_visibility_identity_and_expiry(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("metrics.socket.gethostname", return_value="right"),
            patch("metrics.time.monotonic", return_value=100),
        ):
            path = Path(tmp) / "sample"
            data = dict(
                role="right", checked=85, local={"pods": ["guest only"]}, node=True
            )
            metrics.publish(data, path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(
                metrics.sample(path), dict(role="right", node=True, sampleAge=15)
            )
            self.assertIn("guest only", str(metrics.sample(path, local=True)))
            for invalid in (dict(checked=82), dict(checked=101), dict(role="left")):
                metrics.publish({**data, **invalid}, path)
                with self.assertRaises(ValueError):
                    metrics.sample(path)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_missing_engine_not_counted_as_idle(self):
        with (
            patch("metrics.socket.gethostname", return_value="right"),
            patch("metrics.interval_cpu", return_value=27),
            patch("metrics.memory", return_value={}),
            patch("metrics.run", return_value=None),
            patch(
                "metrics.engine", side_effect=lambda k: None if k == "docker" else []
            ),
            patch.dict("os.environ", {}),
        ):
            result = metrics.collect()
            self.assertIsNone(result["docker"])
            self.assertIsNone(result["node"])
            self.assertIsNone(result["slots"])
            self.assertIsNone(result["qemu"])
            self.assertEqual(result["podman"], [])
            self.assertIsNone(result["local"]["podmanPods"])

    def test_cache_age_included_in_viewer_state(self):
        future = Mock()
        future.result.return_value = dict(sampleAge=3.5)
        poll = monitor.Poll(future=future, started=5)
        poll.tick("left", 9, None, True)
        self.assertEqual(poll.age(12), 6.5)
        payload = dict(
            role="left",
            totalMiB=2,
            availableMiB=1,
            usedMiB=1,
            freeGiB=40,
            memory=50,
            disk=50,
        )
        for value in (18, -1, "bad", None):
            with patch(
                "subprocess.check_output",
                return_value=json.dumps(dict(payload, sampleAge=value)),
            ):
                with self.assertRaises(ValueError):
                    monitor.fetch("left")
