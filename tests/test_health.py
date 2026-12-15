"""Qualification of unavailable data, threshold transitions and retained inventory."""

import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "modules/monitoring/right"),
    str(ROOT / "modules/monitoring/left"),
    str(ROOT / "platform"),
]
import capacity
from verify_boot import verify_mapping


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    instance = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(instance)
    return instance


disk = module("disk_status", "modules/monitoring/right/disk-status.py")
migration = module("guest_claim_move", "modules/workloads/claim_move.py")


health = module("left_health", "modules/monitoring/left/health.py")

class HealthTests(TestCase):
    def test_host_boot_gate_requires_delay_workspace_and_focus(self):
        launch = dict(
            uptime=900,
            workspace=3,
            focusBefore=["0", "operator"],
            focusAfter=["0", "operator"],
        )
        verify_mapping(launch)
        for change in (
            dict(uptime=899),
            dict(workspace=2),
            dict(focusAfter=["3", "viewer"]),
        ):
            with self.assertRaises(ValueError):
                verify_mapping(dict(launch, **change))

    def test_mount_join_and_capacity_bands(self):
        def dev(name, number, kind, fs):
            return dict(
                name=name,
                type=kind,
                fstype=fs,
                size=1024**2,
                label=None,
                **{"maj:min": number},
            )

        devices = [
            dev("vda", "8:0", "disk", None),
            dev("vda1", "8:1", "part", "ext4"),
            dev("vda2", "8:2", "part", "ext4"),
            dev("vda3", "8:3", "part", "swap"),
        ]
        mounts = [
            dict(source="/dev/vda1", target=t, fsroot="/", **{"maj:min": "8:1"})
            for t in ("/bind", "/")
        ]
        with (
            patch.object(disk, "inventory", side_effect=[devices, mounts]),
            patch.object(disk, "mounted_cell", side_effect=str),
        ):
            rows = disk.storage_cells()
        self.assertIn("/", rows)
        self.assertNotIn("/bind", rows)
        self.assertTrue(any("vda2" in x and "unmounted" in x for x in rows))
        self.assertTrue(any("swap" in x for x in rows))
        self.assertEqual(
            [disk.capacity_tone(p) for p in (89, 90, 94, 95)],
            ["good", "warning", "warning", "error"],
        )

    def test_persistent_thresholds_and_rearm(self):
        g = capacity.GIB
        state = capacity.latch({}, 90 * g, 0)
        self.assertTrue(state["warning"]["active"])
        state = capacity.latch(state, 85 * g, 10)
        for now, free in ((20, 86), (300, 85), (310, 91), (609, 91)):
            state = capacity.latch(json.loads(json.dumps(state)), free * g, now)
        self.assertTrue(state["urgent"]["active"])
        state = capacity.latch(state, 91 * g, 610)
        self.assertFalse(state["urgent"]["active"])
        self.assertFalse(state["warning"]["active"])

    def test_oom_history_after_pod_replacement(self):
        dep = dict(spec=dict(selector=dict(matchLabels=dict(app="store"))))
        pod = dict(
            metadata=dict(uid="fixture-id", name="fixture"),
            status=dict(
                containerStatuses=[
                    dict(
                        name="seaweedfs",
                        lastState=dict(
                            terminated=dict(
                                reason="OOMKilled", finishedAt="2025-11-03T00:00:00Z"
                            )
                        ),
                    )
                ]
            ),
        )
        with TemporaryDirectory() as tmp, patch.object(health, "STATE", Path(tmp)):
            for current in ([pod], [pod], []):
                with patch.object(
                    health, "kube", side_effect=[dep, dict(items=current)]
                ):
                    records = health.incidents()
                self.assertEqual(len(records), 1)
            self.assertEqual(
                len((Path(tmp) / "seaweed-incidents.jsonl").read_text().splitlines()), 1
            )

    def test_queue_warning_and_missing_metrics(self):
        from io import BytesIO

        pod = dict(
            metadata=dict(name="collector"),
            status=dict(phase="Running", podIP="127.0.0.1"),
        )
        for size, expected in ((69, False), (70, True), (None, None)):
            lines = [
                'otelcol_exporter_queue_capacity{exporter="otlphttp/langfuse"} 100'
            ]
            if size is not None:
                lines.append(
                    'otelcol_exporter_queue_size{exporter="otlphttp/langfuse"} '
                    + str(size)
                )
            with (
                patch.object(health, "kube", return_value=dict(items=[pod])),
                patch.object(
                    health, "urlopen", return_value=BytesIO("\n".join(lines).encode())
                ),
                patch.object(health.subprocess, "check_output", return_value=""),
            ):
                sample = health.queue("stean", "collector")
            self.assertEqual(sample["warning"], expected)
            self.assertIsNone(sample["enqueueFailed"])

    def test_replaced_target_rejected(self):
        state = dict(
            target="fixture-copy",
            allocationID="owner-id",
            size="16Mi",
            targetUID="first",
        )
        pvc = dict(
            metadata=dict(
                uid="different", labels={"stean.invalid/migration": "owner-id"}
            )
        )
        with (
            patch.object(migration, "command", return_value=b"pvc/fixture-copy"),
            patch.object(migration, "kube", return_value=pvc),
        ):
            with self.assertRaisesRegex(ValueError, "identity changed"):
                migration.ensure_target(state)

    @skipUnless(sys.platform.startswith("linux"), "Linux xattrs and GNU sparse cp on the guest host")
    def test_interrupted_copy_verified_cutover_and_rollback(self):
        from types import SimpleNamespace
        import os

        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            src, dst = base / "original", base / "copy"
            src.mkdir()
            dst.mkdir()
            (src / ".history").write_bytes(b"retained record\n")
            os.link(src / ".history", src / "archive")
            (src / "reference").symlink_to("archive")
            record = base / "fixture.json"
            state = dict(
                deployment="fixture",
                source="original",
                sourceUID="old",
                target="copy",
                targetUID="new",
                replicas={"fixture": 1},
                phase="planned",
            )
            migration.store(record, state)
            mounts = ["original"]

            def perform(action):
                migration.move(SimpleNamespace(action=action, deployment="fixture"))

            def kubectl(*args):
                if args[1] == "pvc":
                    return {"metadata": {"uid": "old"}}
                return {"items": []}

            def interrupt(*args, **kw):
                (dst / ".history").write_bytes(b"incomplete")
                raise InterruptedError()

            with (
                patch.object(migration, "ROOT", base),
                patch.object(migration, "pvc_path", return_value=src),
                patch.object(migration, "ensure_target", return_value=dst),
                patch.object(migration, "kube", side_effect=kubectl),
                patch.object(migration, "scale"),
                patch.object(
                    migration, "switch", side_effect=lambda _, name: mounts.append(name)
                ),
            ):
                with (
                    patch.object(migration.subprocess, "run", side_effect=interrupt),
                    self.assertRaises(InterruptedError),
                ):
                    perform("copy")
                self.assertEqual(json.loads(record.read_text())["phase"], "copying")
                self.assertEqual(mounts, ["original"])
                perform("copy")
                self.assertEqual(migration.inventory(src), migration.inventory(dst))
                self.assertTrue((dst / "archive").samefile(dst / ".history"))
                perform("cutover")
                perform("rollback")
                self.assertEqual(mounts, ["original", "copy", "original"])
                self.assertEqual((src / "reference").read_bytes(), b"retained record\n")
