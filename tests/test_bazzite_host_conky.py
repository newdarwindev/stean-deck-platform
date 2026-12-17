import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1] / "modules/monitoring/bazzite-host"


def load(name):
    spec = importlib.util.spec_from_file_location("host_" + name, ROOT / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BazziteHostConky(unittest.TestCase):
    def test_label_does_not_expose_options_or_paths(self):
        m = load("metrics")
        self.assertEqual(m.label("python3", ["python3", "-u", "/private/render.py", "--token=secret"]), "render.py")
        self.assertEqual(m.label("python3", ["python3", "-c", "secret"]), "python3")
        self.assertEqual(m.label("qemu-system-x86", ["qemu", "-name", "guest=sdp-left,debug-threads=on"]), "QEMU sdp-left")
        self.assertEqual(m.spark([None, 0, 100]), "·▁█")

    def test_separate_panel_preserves_existing_configuration(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            config = Path(d) / "conky"
            units = Path(d) / "units"
            config.mkdir()
            original = config / "conky.conf"
            original.write_text("already installed")
            self.assertIsNone(m.install(config, units, check=True))
            self.assertFalse(units.exists())
            m.install(config, units)
            self.assertEqual(original.read_text(), "already installed")
            self.assertTrue((units / m.UNIT).is_file())
            self.assertTrue((config / "stean-bazzite-host/companion.conf").is_file())
            backup = m.install(config, units)
            self.assertTrue((backup / m.UNIT).is_file())
            self.assertTrue((backup / "stean-bazzite-host/companion.conf").is_file())

    def test_relaunch_confirmation_and_protected_entrypoint(self):
        m = load("controls")
        run = Mock(return_value=subprocess.CompletedProcess([], 1))
        m.launch("relaunch", run=run)
        self.assertEqual(run.call_count, 1)
        run.reset_mock()
        run.return_value = subprocess.CompletedProcess([], 0)
        m.launch("relaunch", run=run)
        args = [call.args[0] for call in run.call_args_list]
        self.assertEqual(args[1], ["/usr/bin/python3", "platform/launch_viewer.py", m.PROFILE])
        self.assertEqual(args[2], [m.SYSTEMCTL, "--user", "stop", m.FRONTEND])
        self.assertEqual(args[1], args[3])
        run.reset_mock()
        run.side_effect = [subprocess.CompletedProcess([], 0), subprocess.CalledProcessError(1, "gate")]
        with self.assertRaises(subprocess.CalledProcessError):
            m.launch("relaunch", run=run)
        self.assertEqual(run.call_count, 2)
