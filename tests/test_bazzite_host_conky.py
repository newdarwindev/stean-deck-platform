import hashlib
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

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

    def test_python_and_qemu_identifiers_cover_option_forms_without_arguments(self):
        m = load("metrics")
        self.assertEqual(m.label("python3.14", ["python3.14", "-uB", "-X", "dev", "/tmp/voice_worker.pyz",
                                               "private_argument"]), "voice_worker.pyz")
        self.assertEqual(m.label("python3", ["python3", "-Wignore", "-m", "project.worker", "--private"]),
                         "project.worker")
        self.assertEqual(m.label("python3", ["python3", "-c", "secret.py"]), "python3")
        self.assertEqual(m.label("qemu-system-x86", ["qemu", "-name=guest=sdp-left,debug-threads=on"]),
                         "QEMU sdp-left")
        self.assertEqual(m.label("qemu-system-x86", ["qemu", "-name", "guest=/private/path"]), "qemu-system-x86")

    def test_host_history_and_named_thermal_limits_are_measured(self):
        m = load("metrics")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            proc, sys = root/"proc", root/"sys"
            proc.mkdir()
            (proc/"stat").write_text("cpu 30 0 10 50 10 0 0 0\n")
            (proc/"meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 400 kB\n")
            for idx, (chip, label, temperature, crit) in enumerate((
                    ("k10temp", "Tctl", "70000", None), ("amdgpu", "edge", "60000", None),
                    ("nvme", "Composite", "48000", "88000"))):
                p = sys/"class"/"hwmon"/f"hwmon{idx}"
                p.mkdir(parents=True)
                for name,value in (("name", chip), ("temp1_label", label),
                                   ("temp1_input", temperature), ("temp1_crit", crit)):
                    if value is not None:
                        (p/name).write_text(value)
            _, before = m.sample(proc, sys)
            (proc/"stat").write_text("cpu 40 0 10 60 10 0 0 0\n")
            (proc/"meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 300 kB\n")
            _, current = m.sample(proc, sys, before)
            self.assertEqual(current["hist"]["CPU"], [None, 50])
            self.assertEqual(current["hist"]["RAM"], [60, 70])
            self.assertIn(("temp", "GPU", "60.0", "", "edge"), current["display"])
            self.assertIn(("temp", "SSD", "48.0", "88.0", "Composite"), current["display"])

    def test_integrated_panel_preserves_both_views(self):
        m = load("install")
        with tempfile.TemporaryDirectory() as d:
            config = Path(d)
            original = config / "conky.conf"
            base = "conky.config = {\n  lua_load = '/local/storage.lua',\n}\nconky.text = [=[\nlegacy metrics ${cpu} ${mem}\n]=]\n"
            original.write_text(base)
            self.assertIsNone(m.install(config, check=True))
            self.assertEqual(original.read_text(), base)
            backup = m.install(config)
            self.assertEqual((backup / "conky.conf").read_text(), base)
            updated = original.read_text()
            self.assertIn("legacy metrics ${cpu} ${mem}", updated)
            self.assertIn("stean_host_view", updated)
            self.assertIn("stean-bazzite-host/metrics.py", updated)
            self.assertEqual(m.augment(updated), updated)
            self.assertTrue((config / "stean-bazzite-host/controls.py").is_file())

    def test_system_layout_preserves_legacy_measures_and_performance(self):
        m = load("install")
        text = r"""conky.config = {
  -- STEAN_BAZZITE_INTEGRATED_V4
}
conky.text = [=[
${if_match ${lua stean_host_view} == 0}${font panel}  CPU${font}${alignr}${cpu}% ${freq_g}
${color1}${cpubar 5}${color}
1 ${cpu cpu1}% 8 ${cpu cpu8}%
${color2}${cpugraph 10,440 244A60 72DCEB -t}${color}
${font panel}  RAM${font}${alignr}${mem} / ${memmax} ${memperc}%
${color3}${membar 5}${color}
${color2}Swap ${swap} / ${swapmax}${alignr}Load ${loadavg 1}
${texeci 10 /usr/bin/python3 /var/home/standart/.config/conky/metrics.py hardware}
legacy storage
legacy runtimes
legacy battery
legacy networking
BUSY${alignr}CPU    RAM
${top name 1}${alignr}${top cpu 1}% ${top mem 1}%
${top name 2}${alignr}${top cpu 2}% ${top mem 2}%
${else}
${voffset 514}<SP>
${endif}
${voffset 22}<SP>
]=]
""".replace("<SP>", " ")
        upgraded = m.augment_system(text)
        self.assertIn(m.SYSTEM_MARKER, upgraded)
        for value in ("memgraph", "gpu_graph", "vram_graph", "cpu cpu8", "freq_g",
                      "stean_system_process 2", "top cpu 2", "top mem 2",
                      "legacy storage", "legacy runtimes", "legacy battery", "legacy networking"):
            self.assertIn(value, upgraded)
        self.assertTrue(upgraded.endswith("${else}\n"+m.PERFORMANCE+m.TAIL))
        self.assertEqual(m.augment_system(upgraded), upgraded)
        self.assertEqual(m.augment_system(text.replace("legacy storage", "${top name 1}")),
                         text.replace("legacy storage", "${top name 1}"))

    def test_acceptance_status_is_specific_and_does_not_copy_private_logs(self):
        m = load("controls")
        with tempfile.TemporaryDirectory(prefix="acceptance-run-") as d:
            log = Path(d)
            (log / "verify.log").write_text(
                "private details\nValueError: left overlay or backing chain mismatch\nmake: error\n")
            self.assertEqual(m.acceptance_failure(log, 2),
                             f"Acceptance blocked: Left disk chain failed verification · {log.name}")
            (log / "verify.log").write_text("AssertionError: secret raw exception\n")
            self.assertEqual(m.acceptance_failure(log, 2), f"Acceptance failed (2) · {log.name}")

    def test_keycap_palette_preserves_data_expressions_and_is_idempotent(self):
        m = load("install")
        before = ("  -- " + m.MARKER + "\n"
                  "  own_window_colour = '111722',\n"
                  "  color2 = 'AAB8CB',\n"
                  "DejaVu Sans:bold:pixelsize=16}  BAZZITE ${cpu} ${mem} ${top cpu 1}\n")
        after = m.presentation(before)
        self.assertIn(m.PRESENTATION_MARKER, after)
        self.assertIn("BAZZITE SYSTEM ${cpu} ${mem} ${top cpu 1}", after)
        self.assertEqual(m.presentation(after), after)

    def test_only_verified_optional_toggle_is_advertised(self):
        m = load("metrics")
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            observer = home / ".local/bin/deck-screen-toggle.py"
            observer.parent.mkdir(parents=True)
            observer.write_bytes(b"known observer")
            check = Mock(side_effect=[
                subprocess.CompletedProcess([], 0, ""),
                subprocess.CompletedProcess([], 0, "  ToggleWorkstation(out b arg_0,"),
            ])
            self.assertFalse(m.workstation_toggle_available(home, check))
            check.assert_not_called()
            with patch.object(m,"TOGGLE_OBSERVER_SHA256",hashlib.sha256(b"known observer").hexdigest()):
                self.assertTrue(m.workstation_toggle_available(home,check))
                check.side_effect = [subprocess.CompletedProcess([],0,""),
                                     subprocess.CompletedProcess([],0,"  FocusWorkstation(out b arg_0,")]
                self.assertFalse(m.workstation_toggle_available(home,check))
                check.side_effect = subprocess.TimeoutExpired([],1)
                self.assertFalse(m.workstation_toggle_available(home,check))

    def test_existing_receipt_must_match_source(self):
        m = load("controls")
        with tempfile.TemporaryDirectory() as d:
            root, state = Path(d) / "root", Path(d) / "state"
            (root / "platform").mkdir(parents=True)
            (root / "profiles").mkdir()
            (root / "platform/launch_viewer.py").touch()
            (root / m.PROFILE).touch()
            (state / "receipts").mkdir(parents=True)
            data = json.dumps({"sourceSHA256": "accepted", "clusterUIDs": {"left": "a", "right": "b"}}).encode()
            (state / "acceptance.json").write_bytes(data)
            (state / "receipts" / (hashlib.sha256(data).hexdigest() + ".json")).write_bytes(data)
            (state / "installed-profile").write_text(m.PROFILE)
            run = Mock(return_value=subprocess.CompletedProcess([], 0, "different"))
            self.assertEqual(m.readiness(root, state, run),
                             "Accepted receipt is for different Stean Deck source.")
            run.return_value = subprocess.CompletedProcess([], 0, "accepted")
            self.assertIsNone(m.readiness(root, state, run))

    def test_acceptance_confirmation_and_fixed_command(self):
        m = load("controls")
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            with patch.object(m, "acceptance_candidate", return_value=("a" * 40, "b" * 64)), patch.object(m, "readiness", return_value=None):
                run = Mock(return_value=subprocess.CompletedProcess([], 1))
                msg = m.run_acceptance(folder, folder, folder, run)
                self.assertIn("cancelled", msg)
                self.assertEqual(run.call_count, 1)
                run.reset_mock()
                run.return_value = subprocess.CompletedProcess([], 0)
                self.assertIn("receipt verified", m.run_acceptance(folder, folder, folder, run))
                self.assertEqual(run.call_args_list[-1].args[0], ["/usr/bin/make", "verify"])
                self.assertEqual(run.call_args_list[-1].kwargs["env"]["SDP_PROFILE"], m.PROFILE)

    def test_performance_upgrade_keeps_system_bytes(self):
        m = load("install")
        old = ("-- STEAN_BAZZITE_INTEGRATED_V2\n${voffset 100}\nsystem-body ${cpu} ${mem}\n"
               "${else}\n${color1}GPU / THERMALS / TOP PROCESSES${color}\n"
               "old view\n${endif}\n]=]\n")
        new = m.augment(old)
        self.assertIn("system-body ${cpu} ${mem}\n", new)
        self.assertIn("--panel", new)
        self.assertNotIn("old view", new)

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
