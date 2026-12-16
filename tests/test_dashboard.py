import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/monitoring/right"))
sys.path.insert(0, str(ROOT / "modules/monitoring"))
from fleet import association, FIXTURE
from layout import positions
from kpi_data import model, percentile
import conky_adapter as adapter


class DashboardTests(unittest.TestCase):
    def test_slot_requires_all_identifiers(self):
        data = json.loads(FIXTURE.read_text())
        job = data["jobs"][0]
        runner = data["runners"][0]
        row = dict(
            id="A",
            repository=job["repository"],
            requested_job=job["id"],
            phase="registered",
            runner_name=runner["name"],
            details=json.dumps(dict(run=[job["run_id"], job["run_attempt"]])),
        )

        def resolve(observed=job, rid="A"):
            return association("active", rid, row, job, observed, runner)

        self.assertIn(job["name"], resolve())
        self.assertEqual(resolve(rid="B"), "unverified association")
        for key in (
            "repository",
            "id",
            "run_id",
            "run_attempt",
            "runner_id",
            "runner_name",
        ):
            self.assertEqual(
                resolve(dict(job, **{key: "mismatch"})), "unverified association", key
            )

    def test_runner_slot_status_includes_repository_before_job_state(self):
        data = json.loads(FIXTURE.read_text())
        job = data["jobs"][1]
        runner = data["runners"][1]
        row = dict(
            id="fixture-resource-1",
            repository=job["repository"],
            requested_job=job["id"],
            phase="destroyed",
            runner_name=runner["name"],
            details=json.dumps(dict(run=[job["run_id"], job["run_attempt"]])),
        )
        result = association(
            "inactive",
            row["id"],
            row,
            job,
            job,
            runner,
        )
        self.assertIn(job["repository"] + " · completed", result)
        self.assertIn(job["name"], result)

    def test_receipt_provenance_missing_phases_and_cohorts(self):
        data = model()
        project = data["runspindle"]
        sums = project["changes"][-1]["totals"]
        self.assertEqual(sum(v["added"] for v in sums.values()), 36)
        self.assertEqual(sum(v["removed"] for v in sums.values()), 12)
        group = project["months"]["2026-12"]["groups"][0]
        self.assertEqual(
            [group[k] for k in ("n", "p50", "p90", "p95")], [3, 80, 96, 98]
        )
        self.assertIsNone(percentile([], 0.5))
        for attempt in project["attempts"]:
            self.assertIsNone(attempt["jobs"][0]["steps"][1]["seconds"])
            path = FIXTURE.with_name(attempt["evidence_url"])
            self.assertEqual(
                json.loads(path.read_text())["checked_out_sha"],
                attempt["checked_out_sha"],
            )
        rendering = adapter.project_models(data)
        current = rendering["runspindle"]["pr"]
        self.assertEqual(
            (current["run"], current["attempt"], current["result"]), (902, 1, "success")
        )
        self.assertNotIn("run", project["pr"])

    def test_reflow_preserves_panel_columns(self):
        for name, (width, height) in adapter.SIZES.items():
            for avail in (580, 616, 745, 923, 1240, 1888):
                bands, total = adapter.bands(name, avail, height)
                for x, y, w, h, dx, dy, scale in bands:
                    self.assertGreaterEqual(scale, 0.70)
                    self.assertLessEqual(dx + scale * w, avail + 0.01)
                    self.assertLessEqual(dy + scale * h, total + 0.01)
                    self.assertLessEqual(x + w, width)
                    self.assertLessEqual(y + h, height)
                if name == "kpi":
                    self.assertEqual(sum(w for x, y, w, h, *_ in bands), 1896)
                    self.assertEqual(
                        len(bands), 3 if avail < 815 else 2 if avail < 1620 else 1
                    )

    def test_replay_does_not_turn_missing_history_into_live_jobs(self):
        from tempfile import TemporaryDirectory

        data = json.loads(FIXTURE.read_text())
        for job in data["jobs"]:
            job.update(started=500 - job["elapsed"], observed=500 - job["sample_age"])
        snapshot = adapter.repo_snapshot(data, 500)
        self.assertEqual(snapshot["owner"], "Local replay")
        self.assertFalse(snapshot["pr_inventory_ok"])
        self.assertFalse(snapshot["coverage"]["offline-repository"]["ok"])
        self.assertEqual(
            sum(repo["pullRequests"]["totalCount"] for repo in snapshot["repos"]), 5
        )
        self.assertNotIn("runner_name", str(snapshot["runs"]))
        self.assertEqual(snapshot["runs"]["runspindle/601/2"]["checked"], 310)
        with TemporaryDirectory() as d:
            path = Path(d)
            adapter.publish(path, "kpi", "test")
            self.assertEqual((path / "conky-kpi/panel.tsv").read_text(), "test")
            with self.assertRaises(ValueError):
                adapter.publish(path, "../unsafe", "test")
            cmd, env = adapter.conky(path, "repos")
            self.assertEqual(env["XDG_RUNTIME_DIR"], str(path))
            self.assertIn("conky", cmd)
            self.assertTrue(Path(env["STEAN_ADAPTER"]).is_file())

    def test_reference_geometry(self):
        windows = positions("right", 960, 864)
        self.assertEqual(windows["STRIX OBSERVE"], (0, 12, 0, 936, 570))
        self.assertEqual(windows["Codex Agents"], (0, 12, 582, 936, 270))
