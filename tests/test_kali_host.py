"""Regressions for the Kali host's storage and delayed viewer startup."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class KaliHostTests(unittest.TestCase):
    def test_boot_grace_boundary(self):
        spec = importlib.util.spec_from_file_location(
            "workspace", ROOT / "modules/desktop/workspace.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.remaining_delay(0), 900)
        self.assertEqual(module.remaining_delay(899.5), 0.5)
        self.assertEqual(module.remaining_delay(900), 0)
        self.assertEqual(module.remaining_delay(1200), 0)

    def test_only_an_active_display_test_can_suppress_following_the_host(self):
        import fcntl

        spec = importlib.util.spec_from_file_location(
            "workspace", ROOT / "modules/desktop/workspace.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory)
            self.assertTrue(module.sizing_allowed(runtime))
            with (runtime / "stean-display-test.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertFalse(module.sizing_allowed(runtime))
            self.assertTrue(module.sizing_allowed(runtime))

    def test_missing_mount_rejected_before_state_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.json"
            state = Path(directory) / "state"
            config.write_text(
                json.dumps(
                    {
                        "mount": str(Path(directory) / "missing"),
                        "uuid": "wrong",
                        "environment": {"SDP_STATE": str(state)},
                    }
                )
            )
            result = subprocess.run(
                [sys.executable, str(ROOT / "modules/hypervisor/installation.py")],
                env={"PATH": "/usr/bin:/bin", "SDP_CONFIG": str(config)},
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(state.exists())
