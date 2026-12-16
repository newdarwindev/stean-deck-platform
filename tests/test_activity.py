"""The compact activity list must preserve project, lineage and last-known-good counts."""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

BASE = Path(__file__).resolve().parents[1] / "modules/monitoring"
sys.path[:0] = [str(BASE), str(BASE / "left")]
from observations_api import Project, scan_projects
from activity import detail, key, summary


class Activity(unittest.TestCase):
    def test_project_scoped_nested_tools_and_clock(self):
        root = dict(
            id="r",
            traceId="abc",
            projectId="one",
            isRootObservation=True,
            name="Codex Turn",
            type="SPAN",
            startTime="2026-12-10T12:34:56+04:00",
            metadata=json.dumps({"attributes.host.name": "left"}),
            input=[{"role": "user", "content": "Read the file"}],
            output="Ready",
        )
        child = dict(
            root,
            id="g",
            isRootObservation=False,
            parentObservationId="r",
            type="GENERATION",
            name="LLM",
        )
        tool = dict(
            child,
            id="t",
            type="TOOL",
            parentObservationId="g",
            name="read_file",
            input={"file": "card"},
            output={"value": "content"},
        )
        foreign = dict(tool, projectId="two", name="other")
        rows = [tool, foreign, child, root]
        self.assertEqual(
            summary(rows),
            [(key(root), ["08:34:56", "left", "Read the file", "read_file", "Ready"])],
        )
        activity, tools, events = detail(root, rows)
        self.assertIn("Ready", activity)
        self.assertEqual(len(events), 3)
        self.assertEqual(len(tools), 1)
        self.assertIn("content", str(tools))
        self.assertNotIn("other", str(events))
        self.assertNotEqual(key(tool), key(foreign))
        self.assertTrue(summary([child]))
        markdown = dict(root, output="**Ready** · 🧭")
        self.assertEqual(summary([markdown])[0][1][-1], "Ready · 🧭")
        self.assertIn("**Ready**", detail(markdown, [markdown])[0])

    def test_catalog_reuses_previous_pages_and_does_not_mutate_an_old_sample(self):
        p = Project.__new__(Project)
        p.project = "one"
        p.verify = Mock()
        item = dict(
            projectId="one",
            environment="test",
            startTime="2026-12-14T07:00:00Z",
            traceId="a",
        )
        first = {
            "data": [item, dict(item, projectId="other", traceId="wrong")],
            "meta": {},
        }
        second = {"data": [item, dict(item, traceId="b")], "meta": {}}
        p.page = Mock(side_effect=[first, second, ConnectionError()])
        before = p.inventory()
        after = p.inventory()
        self.assertEqual(before["test"]["traces"], {"a"})
        self.assertEqual(after["test"]["traces"], {"a", "b"})
        self.assertNotIn("fromStartTime", p.page.call_args_list[0].args[0])
        self.assertIn("fromStartTime", p.page.call_args_list[1].args[0])
        with self.assertRaises(ConnectionError):
            p.inventory()
        self.assertIs(after, p._snapshot)

    def test_slow_diagnostics_do_not_block_other_projects_or_start_duplicate_scans(
        self,
    ):
        from threading import Event
        from queue import Queue
        from http.client import IncompleteRead

        gate = Event()
        self.addCleanup(gate.set)
        slow = Mock()
        slow.inventory.side_effect = lambda: gate.wait(4)
        fast = Mock()
        fast.inventory.return_value = {"fixture-history": {}}
        offline = Mock()
        offline.inventory.side_effect = IncompleteRead(b"")
        projects = {"diagnostics": slow, "archive": fast, "offline": offline}
        events = Queue()
        pending = set()

        def schedule(fn, *args):
            events.put((fn, args))

        def publish(pid, result):
            pending.remove(pid)
            return (pid, result)

        for _ in range(3):
            scan_projects(projects, pending, schedule, publish)
        first = {}
        for i in range(2):
            fn, args = events.get(timeout=2)
            key, data = fn(*args)
            first[key] = data
        self.assertEqual(
            first, {"archive": fast.inventory.return_value, "offline": None}
        )
        self.assertEqual(pending, {"diagnostics"})
        gate.set()
        fn, args = events.get(timeout=2)
        self.assertEqual(fn(*args), ("diagnostics", True))
        for client in projects.values():
            client.inventory.assert_called_once()
        self.assertFalse(pending)

    def test_repeated_cursor_aborts_partial_catalog(self):
        p = Project.__new__(Project)
        p.verify = Mock()
        p.page = Mock(return_value={"data": [], "meta": {"cursor": "a"}})
        with self.assertRaises(ValueError):
            p.inventory()
        self.assertEqual(p.page.call_count, 2)
        self.assertFalse(hasattr(p, "_snapshot"))
