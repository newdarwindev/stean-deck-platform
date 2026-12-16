"""Regression coverage for the RDP monitor's project and cluster boundaries."""

from datetime import datetime, timezone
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
from monitor_data import (
    compact,
    complete,
    index_tools,
    current,
    normalize,
    opening,
    recent,
    reading,
    recovered_exit,
    activity_label,
    fit_columns,
)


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

    def test_last_exit_is_reported_as_history_only_after_confirmed_recovery(self):
        now = datetime(2026, 12, 15, 21, tzinfo=timezone.utc)
        services = dict(
            time=now.isoformat(),
            health=[None, 200],
            ready=[None, 200],
            containers=[["Web", None, None, None, None, True]],
            events=[["Web", "2026-12-15T20:13:04Z", "Error", 1]],
        )
        self.assertIn("Web recovered · previous exit 1", recovered_exit(services, now))
        for change in (
            dict(ready=[None, 503]),
            dict(time="2026-12-15T20:14:00Z"),
            dict(events=[]),
            dict(containers=[["Web", None, None, None, None, False]]),
            dict(containers=[]),
        ):
            self.assertIsNone(recovered_exit({**services, **change}, now))
        self.assertIsNone(recovered_exit(None, now))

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

    def test_shared_transport_keeps_project_auth_per_request(self):
        from io import BytesIO
        from observations_api import Project, transport

        transport.cache_clear()
        self.addCleanup(transport.cache_clear)
        with patch("observations_api.build_opener") as factory:
            reader = factory.return_value.open
            reader.side_effect = [BytesIO(b'{"data":[1]}'), BytesIO(b'{"data":[2]}')]
            for index in (1, 2):
                client = Project.__new__(Project)
                client.origin = "https://left:8443"
                client.auth = "example" + str(index)
                self.assertEqual(client.get("/api/public/projects"), [index])
                request = reader.call_args.args[0]
                self.assertEqual(
                    request.get_header("Authorization"), "Basic " + client.auth
                )
            self.assertEqual(factory.call_count, 1)
            proxy, redirects, handler = factory.call_args.args
            self.assertEqual(proxy.proxies, {})
            self.assertTrue(handler._context.check_hostname)
            self.assertEqual(type(redirects).__name__, "NoRedirect")

    def test_large_generation_history_round_trips_without_truncating_turns(self):
        history = "🪁 turn + message\n" * 2000
        record = dict(self.row, type="GENERATION", input=history, output="ok")
        small = compact(record)
        self.assertLess(len(small["input"]), 1200)
        self.assertLess(len(small["_history"]), 1000)
        self.assertEqual(complete(small), record)
        for kind in ("AGENT", "TOOL", "SPAN"):
            other = dict(record, type=kind)
            self.assertIs(compact(other), other)
            self.assertIs(complete(other), other)
        self.assertFalse(memory_guard.release_buffers())

    def test_monitor_checks_live_page_before_reusing_history(self):
        original = dict(self.row, updatedAt="1")
        previous = [normalize(original, self.client, "cli")]
        self.client.observations.return_value = [original]
        self.assertIs(recent(self.client, "cli", None, previous), previous)
        self.client.observations.assert_called_once_with(
            "cli", fields="core,basic,time"
        )
        for newer in (
            [dict(original, updatedAt="2")],
            [],
            [self.row],
            [dict(original, id="new")],
        ):
            self.client.observations.reset_mock()
            self.client.observations.return_value = newer
            self.assertIsNot(recent(self.client, "cli", None, previous), previous)
            self.assertEqual(self.client.observations.call_count, 2)
        self.client.observations.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            recent(self.client, "cli", None, previous)
        self.assertEqual(previous[0]["updatedAt"], "1")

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

    def test_health_rail_never_substitutes_zero_for_missing_or_stale_queues(self):
        from monitor_data import health_rows

        source = dict(percent=0, diagnostics=dict(percent=96))
        data = dict(
            services=dict(ready=[None, 200]),
            sourceQueue=source,
            volume=dict(usedBytes=10485760),
        )
        self.assertEqual(health_rows(data, 120), [("Health feed", "stale", "warning")])
        self.assertEqual(
            health_rows(data, 30),
            [
                ("Langfuse", "ready", "live"),
                ("Source", "96.0% full", "danger"),
                ("Collector", "unavailable", "muted"),
                ("Objects", "10.0 MiB", "accent"),
            ],
        )
        source["diagnostics"]["percent"] = 70
        self.assertEqual(health_rows(data, 0)[1][2], "warning")
        source["diagnostics"].clear()
        self.assertEqual(health_rows(data, 0)[1][1], "unavailable")

    def test_threads_keep_host_order_and_scroll_in_whole_rows(self):
        from monitor_data import host_order, strip_height

        samples = [
            dict(host=name, model="demo") for name in ("right", "unknown host", "left")
        ]
        self.assertEqual(
            [x["host"] for x in sorted(samples, key=host_order)],
            ["left", "right", "unknown host"],
        )
        self.assertEqual(
            [strip_height(h) for h in (366, 402, 558, 631, 859, 1220)],
            [48, 48, 64, 64, 96, 112],
        )

    def test_unknown_bucket_is_not_an_extra_machine(self):
        caption = "Peak 12 · 3 hosts · 12:35 UTC"
        self.assertIn(
            "2 known", activity_label(caption, ["left", "right", "unknown host"])
        )
        self.assertEqual(activity_label(caption, ["x", "y", "z"]), caption)

    def test_monitor_columns_fit_without_cutting_the_last_field(self):
        from monitor_data import LEADING as leading

        for width, count in (
            (458, 6),
            (600, 6),
            (645, 9),
            (710, 9),
            (880, 12),
            (1250, 12),
        ):
            specs = fit_columns(width)
            self.assertEqual(sum(x[2] for x in specs[:count]), width)
            self.assertCountEqual([x[0] for x in specs], [x[0] for x in leading])
            self.assertEqual(specs[count - 1][0], "totalUsage")
            self.assertIn("@tool_results", [x[0] for x in specs[:count]])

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
        refresh = (ROOT / "modules/desktop/target/refresh.sh").read_text()
        self.assertLess(
            refresh.index("bash \"$base/monitoring/left/install-health.sh\""),
            refresh.index("bash \"$base/monitoring/left/install-graphs.sh\""),
        )
        self.assertIn("/run/user/*/systemd/transient/*", refresh)
        self.assertIn(
            "ln -sfn /etc/systemd/user/stean-monitor-tmux.service", refresh
        )
        self.assertIn("tmux -N list-clients", refresh)
        self.assertIn("Preserving attached tmux clients", refresh)


if __name__ == "__main__":
    unittest.main()
