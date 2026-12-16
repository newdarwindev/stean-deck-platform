"""Checks for the retirement of the old scheduled trace writer."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "modules/monitoring"
sys.path.insert(0, str(BASE))
from observations_api import retired_sample

spec = importlib.util.spec_from_file_location("turn_receipt", BASE / "left/probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class LiveTurns(unittest.TestCase):
    def test_no_timer_or_synthetic_sessions_in_startup_or_acceptance(self):
        script = (ROOT / "modules/telemetry/source.sh").read_text()
        self.assertIn("disable --now stean-synthetic-turn.timer", script)
        self.assertNotIn("OnUnitInactiveSec", script)
        self.assertNotIn("emit.py", script)
        emit = (ROOT / "modules/telemetry/emit.py").read_text()
        self.assertNotIn(".codex/sessions", emit)
        self.assertNotIn("def send():", emit)
        for path in ("tests/acceptance.py", "tests/bazzite_gate.py"):
            gate = (ROOT / path).read_text()
            self.assertIn("is-enabled --quiet stean-synthetic-turn.timer", gate)
            self.assertNotIn("start stean-synthetic-turn", gate)

    def test_only_reserved_live_sessions_excluded(self):
        row = dict(
            name="fixture-read",
            sessionId="session-left",
            environment="codex-cli-direct",
            projectId="conversations",
        )
        self.assertTrue(retired_sample(row))
        self.assertTrue(retired_sample(dict(row, sessionId="session-right")))
        for change in (
            dict(sessionId="cli"),
            dict(projectId="archive"),
            dict(environment="fixture-history"),
        ):
            self.assertFalse(retired_sample(dict(row, **change)))

    def test_verified_turn_needs_cli_identity_generation_and_parent(self):
        def data(role, letter):
            shared = dict(
                sessionId=role + "-uuid",
                traceId=letter * 32,
                projectId="conversations",
                environment="codex-cli-direct",
            )
            meta = {
                "codex.thread_id": shared["sessionId"],
                "codex.host": role,
                "codex.cli_version": "1",
                "codex.turn_id": "x",
            }
            return [
                dict(
                    shared,
                    name="Codex Turn",
                    metadata=meta,
                    id="1",
                    isRootObservation=True,
                ),
                dict(
                    shared,
                    name="LLM",
                    type="GENERATION",
                    inputUsage=12,
                    outputUsage=4,
                    parentObservationId="1",
                ),
            ]

        rows = data("left", "a") + data("right", "b")
        project = Mock(project="conversations")
        project.page.side_effect = [
            dict(meta=dict(cursor="next"), data=rows[:3]),
            dict(meta={}, data=rows[3:]),
        ]
        self.assertEqual(probe.verify(project), {"left": "a" * 32, "right": "b" * 32})
        for n, change in [
            (0, dict(metadata={})),
            (1, dict(parentObservationId="0")),
            (3, dict(inputUsage=0)),
            (2, dict(isRootObservation=False)),
            (2, dict(sessionId="wrong")),
        ]:
            records = deepcopy(rows)
            records[n].update(change)
            project.page.side_effect = [dict(meta={}, data=records)]
            with self.assertRaises(ValueError):
                probe.verify(project)
