"""Attribution must fail closed when an isolated runner reports a stale identity."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/runner"))
from attribution import attribute


class Attribution(unittest.TestCase):
    def setUp(self):
        self.observer = {"ActiveState": "active", "resource_id": "resource-a"}
        self.resource = {
            "id": "resource-a",
            "repository": "stean/checks",
            "requested_job": 12,
            "runner_name": "stean-slot-0",
            "phase": "assigned",
            "details": {"run_id": 30, "runner_id": 100},
        }
        self.job = {
            "id": 12,
            "run_id": 30,
            "runner_id": 100,
            "runner_name": "stean-slot-0",
            "status": "in_progress",
        }

    def test_matching_assignment_uses_first_reservation_title(self):
        result = attribute(self.observer, self.resource, self.job, "Disk checksum")
        self.assertEqual(result, {"state": "assigned", "job": "Disk checksum"})

    def test_mismatches_withhold_job(self):
        for name in self.job.keys() - {"status"}:
            with self.subTest(field=name):
                result = attribute(
                    self.observer,
                    self.resource,
                    {**self.job, name: None},
                    "Disk checksum",
                )
                self.assertEqual(result, {"state": "unverified association"})
        self.assertEqual(
            attribute(
                {**self.observer, "resource_id": "resource-b"},
                self.resource,
                self.job,
                "Disk checksum",
            ),
            {"state": "unverified association"},
        )
