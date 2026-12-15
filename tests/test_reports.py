"""Guest health, scoped browser navigation and offline projections."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).resolve().parents[1] / "modules/monitoring"
sys.path[:0] = [str(BASE), str(BASE / "left")]
from browsers import destinations, rectangles
from native_ui import heavy, browser_path
from modules.monitoring.left.health import queue_sample
from overview import inventory
from observations_api import Project
from pages import home
from renew import usable


class Reports(unittest.TestCase):
    def test_none_zero_and_warning_on_both_exporters(self):
        self.assertIsNone(queue_sample({})["warning"])
        for usage, value in ((0, False), (699, False), (700, True)):
            self.assertEqual(
                queue_sample({"queue_size": usage, "queue_capacity": 1000})["warning"],
                value,
            )

    def test_layout_and_navigation(self):
        for w, h in [(636, 536), (956, 733), (1275, 1109)]:

            def split(area, weights, gap):
                x, y, width, height = area
                self.assertEqual((weights, gap), ([55, 45], 0))
                n = width * 55 // 100
                return [(x, y, n, height), (x + n, y, width - n, height)]

            with patch("browsers.package", return_value=Mock(pane_geometries=split)):
                a, b = rectangles(w, h)
            self.assertEqual(a[2] * a[3] + b[2] * b[3], w * h)
            self.assertEqual(a[2] if w < 1000 else a[3], w if w < 1000 else h)
        urls = dict(diagnostics="d", sessions="s")
        self.assertEqual(destinations("native", urls), ("d", "s"))
        self.assertEqual(destinations("sessions", urls), (None, "s"))
        self.assertTrue(all(destinations("home", urls)))
        for endpoint in (
            "http://localhost:8443/project/a/traces/t",
            "https://example.org/",
            "https://localhost:8443/api/public",
        ):
            with self.assertRaises(ValueError):
                destinations("trace", urls, endpoint)
        self.assertIn(
            "&lt;test&gt;", home([("label", "<test>", "https://localhost:8443")])
        )

    def test_login_and_xfce_display_identity(self):
        def path(display):
            return browser_path(Path("/tmp"), display, "sessions")

        self.assertEqual(path(":10"), path(":10.0"))
        self.assertNotEqual(path(":10"), path(":11.0"))
        self.assertNotEqual(path(":10"), path(":10.1"))

    def test_heavy_apps_release_browser_cache_on_return(self):
        self.assertTrue(heavy("https://localhost:8443/project/diagnostics/traces"))
        self.assertTrue(heavy("https://localhost:8444/boards/Stean-status"))
        for url in (
            "about:blank",
            "file:///home/operator/home.html",
            "https://localhost:8444/deck/overview.html",
        ):
            self.assertFalse(heavy(url))

    def test_renewal_window(self):
        now = datetime.now(timezone.utc)
        self.assertFalse(usable({}, now))
        for hours, expected in [(3, False), (12, False), (14, True)]:
            session = {
                "user": {"id": "one"},
                "expires": (now + timedelta(hours=hours)).isoformat(),
            }
            self.assertEqual(usable(session, now), expected)

    def test_minimal_private_checkpoint_never_mixes_projects_or_preserves_content(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "state.json"
            for identity in ["first", "first", "second"]:
                exists = file.exists()
                p = Project.__new__(Project)
                p.project = identity
                p.verify = Mock()
                p.page = Mock(
                    return_value=dict(
                        meta={},
                        data=[
                            dict(
                                environment="a",
                                projectId=identity,
                                traceId=identity,
                                input="NEVER_PUBLISH",
                                startTime="2026-12-10T00:00:00Z",
                            )
                        ],
                    )
                )
                result = inventory(p, file)
                self.assertEqual(result["a"]["traces"], {identity})
                self.assertNotIn("NEVER_PUBLISH", file.read_text())
                self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                self.assertEqual(
                    "fromStartTime" in p.page.call_args.args[0],
                    exists and identity == "first",
                )
                self.assertEqual(json.loads(file.read_text())["project"], identity)
