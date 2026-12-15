"""Private API fixtures have fixed destinations and expose only bounded counts."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/telemetry"), str(ROOT / "modules/monitoring")]
import mock_langfuse as lf
from mock_llm import turn_request, tool_arguments
from observations_api import NoRedirect


class TestReports(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.row = dict(
            projectId="project",
            type="GENERATION",
            id="sample",
            input="PRIVATE",
            model="PRIVATE",
            totalUsage=24,
            statusMessage="PRIVATE",
            startTime=self.now.isoformat(),
            latency=0.15,
        )
        self.project = Mock(origin="https://left:8443", project="project")
        self.project.page.return_value = {
            "status": "OK",
            "data": [self.row],
            "meta": {"cursor": "PRIVATE"},
        }

    def test_every_report_reads_project_first_and_omits_payloads(self):
        for name in lf.REPORTS:
            with self.subTest(name=name):
                self.project.reset_mock()
                data = lf.query(name, self.project, self.now)
                self.project.verify.assert_called_once()
                self.assertNotIn("PRIVATE", str(data))
                path = self.project.page.call_args.args[0]
                self.assertTrue(path.startswith("/api/public/"))
                for key in ("metadata", "%2Cio", "prompt", "PRIVATE"):
                    self.assertNotIn(key, path)
                response = lf.result(
                    name, "left", f"STEAN-REPORT {name} left " + json.dumps(data)
                )
                self.assertTrue(response.startswith("**"))
                self.assertNotIn("PRIVATE", response)
                if name not in ("health", "ready"):
                    self.assertIn("first page only", response)
        self.assertEqual(lf.query("latency", self.project, self.now)["median"], 150)
        self.assertEqual(lf.query("tokens", self.project, self.now)["total"], 24)
        self.assertIsNone(lf.query("tokens", self.project, self.now)["input"])
        self.assertEqual(lf.summary("tokens", [], self.now)["total"], None)

    def test_reject_misrouting_and_untrusted_return_values(self):
        self.row["projectId"] = "other"
        with self.assertRaises(ValueError):
            lf.query("tokens", self.project, self.now)
        self.project.origin = "https://unrelated.invalid"
        self.project.reset_mock()
        with self.assertRaises(ValueError):
            lf.query("summary", self.project, self.now)
        self.project.verify.assert_not_called()
        self.assertIsNone(
            NoRedirect().redirect_request(
                None, None, 302, "", {}, "https://other.invalid"
            )
        )
        for returned in (
            '{"rows":"PRIVATE"}',
            '{"PRIVATE":5}',
            '{"rows":NaN}',
            "PRIVATE",
        ):
            value = lf.result(
                "tokens", "right", "STEAN-REPORT tokens right " + returned
            )
            self.assertNotIn("PRIVATE", value)
            self.assertIn("unavailable", value)

    def test_only_fixed_reports_run_and_diagnostics_stay_on_left(self):
        with patch("mock_llm.socket.gethostname", return_value="right"):
            self.assertEqual(turn_request(".langfuse diagnostics")[2], "direct")
            self.assertEqual(turn_request(".langfuse archive")[2], "direct")
            self.assertEqual(turn_request(".langfuse tokens; other")[2], "direct")
            report, tag, phase = turn_request(".langfuse tokens")
            self.assertEqual(phase, "tool")
            self.assertTrue(
                tool_arguments(report["id"])["cmd"].endswith("mock_langfuse.py tokens")
            )
            summary, _, phase = turn_request(
                [
                    {"role": "user", "content": ".langfuse tokens"},
                    {
                        "type": "function_call_output",
                        "call_id": tag,
                        "output": 'STEAN-REPORT tokens right {"rows":4,"input":48}',
                    },
                ]
            )
            self.assertEqual(phase, "reply")
            self.assertIn("input  48", summary["reply"])
