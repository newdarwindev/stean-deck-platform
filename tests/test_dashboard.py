import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"modules/monitoring/right"))
sys.path.insert(0,str(ROOT/"modules/monitoring"))
from fleet import association, FIXTURE
from layout import positions
from kpi_data import model,percentile
from kpi_render import render


class DashboardTests(unittest.TestCase):
    def test_slot_requires_all_identifiers(self):
        data=json.loads(FIXTURE.read_text())
        job=data["jobs"][0]
        runner=data["runners"][0]
        row=dict(id="A",repository=job["repository"],requested_job=job["id"],phase="registered",
                 runner_name=runner["name"],details=json.dumps(dict(run=[job["run_id"],job["run_attempt"]])))
        def resolve(observed=job, rid="A"):
            return association("active",rid,row,job,observed,runner)
        self.assertIn(job["name"],resolve())
        self.assertEqual(resolve(rid="B"),"unverified association")
        for key in ("repository","id","run_id","run_attempt","runner_id","runner_name"):
            self.assertEqual(resolve(dict(job,**{key:"mismatch"})),"unverified association",key)

    def test_receipt_provenance_missing_phases_and_cohorts(self):
        data=model()
        project=data["runspindle"]
        sums=project["changes"][-1]["totals"]
        self.assertEqual(sum(v["added"] for v in sums.values()),36)
        self.assertEqual(sum(v["removed"] for v in sums.values()),12)
        group=project["months"]["2026-12"]["groups"][0]
        self.assertEqual([group[k] for k in ("n","p50","p90","p95")],[3,80,96,98])
        self.assertIsNone(percentile([],0.5))
        for attempt in project["attempts"]:
            self.assertIsNone(attempt["jobs"][0]["steps"][1]["seconds"])
            path=FIXTURE.with_name(attempt["evidence_url"])
            self.assertEqual(json.loads(path.read_text())["checked_out_sha"],attempt["checked_out_sha"])
        self.assertIn("36",str(render(data)))

    def test_reference_geometry(self):
        windows=positions("right",960,864)
        self.assertEqual(windows["STRIX OBSERVE"],(0,12,0,936,570))
        self.assertEqual(windows["Codex Agents"],(0,12,582,936,270))
