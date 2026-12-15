"""Regression coverage for the RDP monitor's project and cluster boundaries."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/monitoring/left"))
import graph_source as graphs
import memory_guard
from monitor_data import index_tools, current, normalize, opening, recent, reading


class MonitorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.client = Mock(
            project="conversation",
            trace_url="https://localhost:8443/project/conversation/traces",
        )
        self.row = dict(
            id="one",
            environment="cli",
            traceId="a/b",
            projectId="conversation",
            metadata={
                "attributes.codex.host": "left",
                "attributes.codex.tool_name": "read",
            },
        )

    def test_normalization_preserves_record_and_excludes_other_projects(self):
        row = normalize(self.row, self.client, "cli")
        self.assertEqual(row["metadata"]["codex.host"], "left")
        self.assertEqual(row["_raw_metadata"], self.row["metadata"])
        self.assertEqual(row["_trace_url"], self.client.trace_url + "/a%2Fb")
        self.assertNotIn("codex.host", self.row["metadata"])
        for change in ({"environment": "other"}, {"projectId": "other"}):
            with self.assertRaises(ValueError):
                normalize(dict(self.row, **change), self.client, "cli")
        record = dict(self.row, metadata=json.dumps({"attributes.host.name": "right"}))
        self.assertEqual(
            normalize(record, self.client, "cli")["metadata"]["codex.host"], "right"
        )
        record["metadata"] = {"codex.host": "right", "attributes.codex.host": "left"}
        self.assertEqual(
            normalize(record, self.client, "cli")["metadata"]["codex.host"], "right"
        )

    def test_historical_boundaries_and_return_to_last_environment(self):
        self.client.observations.return_value = [self.row]
        self.assertEqual(len(recent(self.client, "cli", "2025-12-01T00:00:00Z")), 1)
        self.client.observations.assert_called_once_with(
            "cli", fromStartTime="2025-11-01T00:00:00+00:00"
        )
        entries = {"first": {"latest": "2026-01"}, "second": {"latest": "2026-02"}}
        self.assertEqual(opening(entries, None), "second")
        self.assertEqual(opening(entries, "first"), "first")
        entries["codex-cli-direct"] = {}
        self.assertEqual(opening(entries, "missing"), "codex-cli-direct")
        self.assertIsNone(opening({}, "first"))

    def test_nested_observations_link_without_cross_project_or_double_count(self):
        root = dict(self.row, id="root")
        generation = dict(root, id="g", parentObservationId="root")
        tool = dict(root, id="t", type="TOOL", parentObservationId="g")
        foreign = dict(root, id="g", projectId="another", parentObservationId="other")
        direct = lambda rows: {("conversation", "a/b", "g"): [tool]}
        rows = [
            root,
            generation,
            tool,
            foreign,
            dict(root, id="cycle", parentObservationId="cycle"),
        ]
        groups = index_tools(rows, direct)
        self.assertEqual(groups[("conversation", "a/b", "root")], [tool])
        self.assertEqual(len(groups), 2)
        self.assertEqual(
            index_tools(rows, lambda _: groups)[("conversation", "a/b", "root")], [tool]
        )

    def test_graph_caps_and_verified_cluster(self):
        binding = self.store / "uid"
        binding.write_text("known")
        with (
            patch.object(graphs, "BINDING", binding),
            patch("socket.gethostname", return_value="left"),
            patch("subprocess.check_output", side_effect=["different"]) as command,
        ):
            with self.assertRaises(ValueError):
                graphs.sample("threads", "SELECT", 300)
            self.assertEqual(command.call_count, 1)
        with (
            patch.object(graphs, "checked_cluster"),
            patch("subprocess.check_output", return_value=b"") as command,
        ):
            result = graphs.sample("history", "SELECT", 22001)
            args = command.call_args.args[0]
            self.assertEqual(result["end"], 21900)
            for item in (
                "--param_since=300000000",
                "--param_until=21900000000",
                "--readonly",
                "--max_execution_time",
                "--max_threads",
                "134217728",
            ):
                self.assertIn(item, args)
        text = graphs.query_text(
            "has(metadata_names, 'codex.host') metadata_values[indexOf(metadata_names, 'codex.host')]"
        )
        self.assertIn("hasAny(", text)
        self.assertIn("attributes.codex.host", text)

    def test_graphs_publish_only_the_guest_projection(self):
        row = dict(
            host='"right"',
            model="guest-model",
            thread="abc",
            project="xyz",
            bucket=40,
            observations=3,
            latest=47,
            input="private",
        )
        item = graphs.projection("threads", row)
        self.assertNotIn("input", item)
        self.assertEqual(item["host"], "right")
        self.assertNotEqual(item["thread"], row["thread"])
        self.assertNotEqual(item["project"], row["project"])
        raw = graphs.projection("threads", dict(row, model="not a model", host="other"))
        self.assertEqual((raw["host"], raw["model"]), ("", ""))
        with self.assertRaises(ValueError):
            graphs.projection("history", dict(row, traces=-1))

    def test_graph_last_good_is_stale_until_refresh(self):
        path = self.store / "threads.json"
        data = dict(checked=90, status="OK", rows=[{"observations": 4}])
        with (
            patch.object(graphs, "HOME", self.store),
            patch.object(
                graphs, "sample", side_effect=[data, TimeoutError, TimeoutError, data]
            ),
        ):
            self.assertEqual(reading(path), {})
            self.assertEqual(graphs.poll("threads", "", 0), (0, 5))
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            self.assertTrue(current(reading(path), 100, 20))
            self.assertFalse(current(reading(path), 110, 20))
            self.assertFalse(current(reading(path), 89, 20))
            self.assertEqual(graphs.poll("threads", "", 0), (1, 30))
            self.assertFalse(current(reading(path), 100, 20))
            self.assertEqual(graphs.poll("threads", "", 8), (9, 300))
            self.assertEqual(reading(path)["rows"], data["rows"])
            self.assertEqual(graphs.poll("threads", "", 9), (0, 5))
            self.assertTrue(current(reading(path), 100, 20))

    def test_memory_limit_latches_without_allocating_the_limit(self):
        marker = self.store / "blocked"
        self.assertTrue(memory_guard.permitted(120.1, marker))
        self.assertFalse(marker.exists())
        self.assertFalse(memory_guard.permitted(500, marker))
        self.assertEqual(
            marker.read_text().strip(), "🟨⚠️💾 MEMORY WARNING: 500.0 MB RSS 💾⚠️🟨"
        )
        units = (ROOT / "modules/monitoring/left/install-graphs.sh").read_text()
        self.assertIn("MemoryMax=476M", units)
        self.assertIn(
            f"ExecCondition=/usr/bin/test ! -f %h/.cache/conky/{memory_guard.MARKER.name}",
            units,
        )
        self.assertIn("PartOf=stean-ui.service", units)
        self.assertIn("Restart=always", units)


if __name__ == "__main__":
    unittest.main()
