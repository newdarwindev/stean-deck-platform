"""Controller and retained-installation invariants shared by Mac and Linux."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "platform"),
    str(ROOT / "modules/workloads"),
    str(ROOT / "modules/hypervisor"),
]
from controller import selection
from lab_profile import load_profile
from qualify import (
    admit_memory,
    check_host,
    check_profile,
    pool_reserve,
    receipt,
    wait_kvm,
)


class RetainedInstallation(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(ROOT / "profiles/strix.json")

    def test_startup_defers_for_seat_access_then_fails_closed(self):
        delays = []
        checks = iter((False, False, True))
        wait_kvm(3, lambda *args: next(checks), delays.append)
        self.assertEqual(delays, [1, 1])
        with self.assertRaisesRegex(RuntimeError, "KVM"):
            wait_kvm(2, lambda *args: False, delays.append)
        self.assertEqual(sum(delays), 3)

    def test_refresh_reconciles_homarr_without_replacing_the_board(self):
        spec = importlib.util.spec_from_file_location(
            "retained_refresh_homarr", ROOT / "platform/refresh.py"
        )
        refresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(refresh)
        with patch.object(refresh, "remote") as remote:
            refresh.reconcile_homarr()
        remote.assert_called_once_with(
            "left", "sudo python3 /opt/stean/modules/workloads/homarr.py", timeout=120
        )

    def test_guest_start_and_update_share_physical_reserve(self):
        gib = 1024**3
        host = self.profile["host"]
        with patch("qualify.output") as query:

            def check(used, metadata):
                lv = dict(
                    lv_size=200 * gib, data_percent=used, metadata_percent=metadata
                )
                query.return_value = json.dumps({"report": [{"lv": [lv]}]})
                return pool_reserve(host)

            self.assertEqual(check(50, 10), 100 * gib)
            for usage in ((51, 10), (25, 90)):
                with self.assertRaisesRegex(RuntimeError, "thin pool"):
                    check(*usage)

    def test_updating_mock_assets_keeps_the_existing_gateways(self):
        spec = importlib.util.spec_from_file_location(
            "retained_refresh", ROOT / "platform/refresh.py"
        )
        refresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(refresh)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(refresh, "STATE", Path(tmp)),
            patch.object(refresh, "ROOT", Path(tmp)),
            patch.object(refresh, "remote") as remote,
            patch.object(refresh, "run") as run,
        ):
            folder = Path(tmp) / "modules/telemetry"
            folder.mkdir(parents=True)
            core, mock = folder / "source.sh", folder / "mock_llm.py"
            files = [core, mock]
            for path in files:
                path.write_text("original")
            marker = Path(tmp) / "split-telemetry.sha256"
            marker.write_text(refresh.digest(files))
            with patch.object(refresh, "tracked", return_value=files):
                refresh.reconcile_telemetry()
                refresh.reconcile_telemetry()
                remote.assert_not_called()
                asset = folder / "fixtures/game.html"
                asset.parent.mkdir()
                files.append(asset)
                for path in (asset, mock):
                    remote.reset_mock()
                    path.write_text("changed")
                    refresh.reconcile_telemetry()
                    refresh.reconcile_telemetry()
                    run.assert_not_called()
                    self.assertEqual(
                        [
                            c.args[0]
                            for c in remote.call_args_list
                            if "restart stean-mock-llm" in c.args[1]
                        ],
                        ["left", "right"],
                    )
                saved = marker.read_text()
                remote.side_effect = OSError()
                asset.write_text("retry")
                with self.assertRaises(OSError):
                    refresh.reconcile_telemetry()
                self.assertEqual(marker.read_text(), saved)
                remote.side_effect = None
                core.write_text("changed")
                refresh.reconcile_telemetry()
                self.assertEqual(run.call_count, 2)

    def test_strix_selects_only_its_matching_profile(self):
        self.assertEqual(selection("strix", None), ("profiles/strix.json", "kali"))
        self.assertEqual(
            selection("bazzite", None), ("profiles/bazzite.json", "bazzite")
        )
        for host, path in (
            ("strix", "profiles/bazzite.json"),
            ("bazzite", "profiles/strix.json"),
            ("-x", None),
            ("host;touch", None),
            ("host", "profiles/../x.json"),
        ):
            with self.assertRaises(ValueError):
                selection(host, path)

    def test_payload_readable_by_service_under_private_controller_umask(self):
        from io import BytesIO
        import tarfile
        from payload import write_payload

        data = BytesIO()
        with tempfile.TemporaryDirectory() as directory:
            a, b = (Path(directory) / name for name in ("a", "b"))
            for path, mode in ((a, 0o600), (b, 0o700)):
                path.write_text("tracked")
                path.chmod(mode)
            write_payload(data, {"src/a": a, "bin/b": b})
            data.seek(0)
            with tarfile.open(fileobj=data, mode="r:gz") as bundle:
                entries = [(e.name, e.mode, e.uid) for e in bundle]
                self.assertEqual(entries, [("src/a", 0o644, 0), ("bin/b", 0o755, 0)])
            for invalid in ("../private", "/other"):
                with self.assertRaises(ValueError):
                    write_payload(BytesIO(), {invalid: a})
            with self.assertRaises(ValueError):
                write_payload(BytesIO(), {"directory": Path(directory)})

    def test_ubuntu_ui_is_additive_pinned_and_skips_existing_typelibs(self):
        import ui_deps
        from unittest.mock import Mock

        pins = ui_deps.packages("viewer")
        kiosk = ui_deps.packages("kiosk")
        self.assertEqual((len(pins), len(kiosk)), (24, 8))
        self.assertIn("python3-xlib", {item["package"] for item in pins})
        self.assertNotIn("python3-xlib", {item["package"] for item in kiosk})
        self.assertIn("gir1.2-poppler-0.18", {item["package"] for item in pins})
        self.assertNotIn("gir1.2-poppler-0.18", {item["package"] for item in kiosk})
        self.assertNotIn("gir1.2-vte-2.91", {p["package"] for p in kiosk})
        self.assertEqual(ui_deps.packages("right"), ui_deps.packages("left"))
        self.assertEqual(ui_deps.packages("left")[0]["package"], "python3-gi-cairo")
        kali = {p["package"]: p for p in ui_deps.packages("right")}
        vte = kali["gir1.2-vte-2.91"]
        self.assertEqual(vte["version"], "0.84.1-1")
        self.assertEqual(len(vte["sha256"]), 64)
        self.assertIn("snapshot.debian.org", vte["url"])
        probe = Mock(return_value="available")
        ui_deps.install("right", probe, None)
        self.assertIn("from gi.repository import Vte", probe.call_args.args[1])
        with self.assertRaises(ValueError):
            ui_deps.packages("unknown")
        self.assertEqual(
            ui_deps.missing(pins, {p["package"]: p["version"] for p in pins}), []
        )
        with self.assertRaises(ValueError):
            ui_deps.missing(pins, {pins[0]["package"]: "different"})
        run = Mock(return_value="available")
        ui_deps.install("viewer", run, None)
        self.assertEqual(run.call_count, 1)
        self.assertIn("libinput_drv.so", run.call_args.args[1])
        for package in ("xserver-xorg-input-libinput", "xinput", "libinput10"):
            self.assertIn(package, {p["package"] for p in pins})
            self.assertNotIn(package, {p["package"] for p in kiosk})
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / Path(pins[0]["filename"]).name).write_text("corrupt")
            with self.assertRaises(RuntimeError):
                ui_deps.cached(pins[0], Path(directory))

    def test_guest_compression_requires_a_new_ram_device(self):
        import subprocess

        service = ROOT / "modules/desktop/target/compressed-memory.sh"
        subprocess.run(["bash", "-n", str(service)], check=True)
        text = service.read_text()
        # No host path, disk target, existing device selection or reset.
        operations = [
            "test -f /opt/stean/.persistent-workstation",
            'case "$(hostname -s)"',
            "flock -x",
            "if [[ -s stean-zram.device ]]",
            "failSwapOn: false",
            "modprobe zram num_devices=0",
            "/sys/class/zram-control/hot_add",
            "dev=/dev/zram$id",
            'cat "$sys/disksize"',
            "lsblk -dn -o MAJ:MIN",
            'mkswap --quiet -L stean-zram "$dev"',
            'swapon -p 100 "$dev"',
        ]
        indexes = [text.index(line) for line in operations]
        self.assertEqual(indexes, sorted(indexes))
        for operation in (
            "swapoff",
            "zramctl --reset",
            "/etc/fstab",
            "/dev/zram0",
            "/srv/stean-deck",
        ):
            self.assertNotIn(operation, text)

    def test_compression_growth_preserves_live_swaps_and_allocation_bound(self):
        import subprocess

        # Exercise only the accounting section, against a temporary proc/sys
        # tree. No device or swap command can run from this test.
        text = (ROOT / "modules/desktop/target/compressed-memory.sh").read_text()
        sizes = text[text.index('case "$(hostname') : text.index("cd /run")]
        count = text[text.index("owned=0") : text.index("# Keep general")]
        foreign = text[text.index("if [[ $(awk 'END") : text.index("modprobe ")]
        plan = sizes.replace("$(hostname -s)", "$1") + count + foreign
        script = (
            'set -eu\nblkid() { echo "$LABEL"; }\n'
            + plan.replace("/sys/block", "blocks").replace("/proc/swaps", "swaps")
            + '\necho "grow $size"'
        )

        def simulate(role, devices=(), extra="", label="stean-zram"):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                active = ""
                for i, mb in enumerate(devices):
                    block = root / f"blocks/zram{i}"
                    block.mkdir(parents=True)
                    (block / "disksize").write_text(str(mb * 1048576))
                    active += f"/dev/zram{i}\n"
                (root / "stean-zram.device").write_text(active)
                (root / "swaps").write_text("Filename\n" + active + extra)
                return subprocess.check_output(
                    ["bash", "-c", 'LABEL="$2"\n' + script, "budget", role, label],
                    cwd=folder,
                    text=True,
                ).strip()

        self.assertEqual(simulate("right"), "grow 2048")
        self.assertEqual(simulate("left"), "grow 1024")
        self.assertEqual(simulate("right", [768]), "grow 1280")
        self.assertEqual(simulate("right", [768, 1280]), "")
        self.assertEqual(simulate("right", [2048]), "")
        self.assertEqual(simulate("left", [1024]), "")
        self.assertIn("unchanged", simulate("right", [768], "/dev/other\n"))
        self.assertIn("unchanged", simulate("left", extra="/dev/other\n"))
        with self.assertRaises(subprocess.CalledProcessError):
            simulate("right", [768], label="other")
        with self.assertRaises(subprocess.CalledProcessError):
            simulate("viewer")

    def test_admit_running_guests_only_once(self):
        self.assertEqual(admit_memory(self.profile, set(), 17280), 11136)
        with self.assertRaises(RuntimeError):
            admit_memory(self.profile, set(), 17279)
        self.assertEqual(
            admit_memory(self.profile, {"left", "kiosk", "right"}, 7296), 1152
        )
        self.assertEqual(
            admit_memory(self.profile, set(self.profile["roles"]), 6144), 0
        )

    def test_cold_boot_checks_reserve_without_a_gui(self):
        import qualify
        import types
        from unittest.mock import patch

        settings = {"mount": self.profile["host"]["mount"]}
        modules = dict(
            guest=types.SimpleNamespace(
                PROFILE=self.profile, STATE=Path("/srv/stean-deck/state")
            ),
            installation=types.SimpleNamespace(settings=settings),
        )
        with (
            patch.dict(sys.modules, modules),
            patch.object(qualify, "wait_kvm"),
            patch.object(qualify, "pool_reserve", return_value=250 * qualify.GIB),
            patch.object(
                qualify.shutil,
                "disk_usage",
                return_value=types.SimpleNamespace(free=100 * qualify.GIB),
            ),
            patch.object(qualify, "units", return_value=set(self.profile["roles"])),
            patch.object(qualify, "available_mib", side_effect=[7296, 7295]),
        ):
            qualify.before_start("viewer")
            with self.assertRaisesRegex(RuntimeError, "host reserve"):
                qualify.before_start("viewer")
            with self.assertRaisesRegex(RuntimeError, "Unknown service"):
                qualify.before_start("invalid")

    def test_rejects_arch_os_and_virtualization_mismatch(self):
        check_host(self.profile, "kali", "x86_64", True)
        for case in [
            ("bazzite", "x86_64", True),
            ("kali", "aarch64", True),
            ("kali", "x86_64", False),
            ("other", "x86_64", True),
        ]:
            with self.assertRaises(RuntimeError):
                check_host(self.profile, *case)

    def test_migration_cannot_resize_or_readdress_retained_guests(self):
        old = load_profile(ROOT / "profiles/bazzite.json")
        check_profile(old, self.profile)
        for key, value in (
            ("ram", 3000),
            ("cpu", 8),
            ("ssh", 32444),
            ("disk", 20),
            ("ip", "10.0.0.3"),
        ):
            changed = copy.deepcopy(self.profile)
            changed["roles"]["left"][key] = value
            with self.assertRaises(RuntimeError):
                check_profile(old, changed)

    def test_boot_network_definitions_have_unique_names_and_stable_macs(self):
        from network import runtime_units

        files = runtime_units("10.182.44.11", 32211, self.profile["subnet"])
        self.assertEqual(len({entry["path"] for entry in files}), len(files))
        self.assertEqual(len(files), 4)
        for entry in files:
            if entry["path"].endswith(".link"):
                self.assertIn("NamePolicy=\nName=", entry["content"])

    def test_receipt_requires_byte_exact_archive_and_unique_clusters(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            (state / "receipts").mkdir()
            for right in ("R", "L"):
                data = json.dumps(
                    {"clusterUIDs": {"left": "L", "right": right}}
                ).encode()
                (state / "acceptance.json").write_bytes(data)
                archive = (
                    state / "receipts" / (hashlib.sha256(data).hexdigest() + ".json")
                )
                archive.write_bytes(data)
                if right == "L":
                    with self.assertRaises(RuntimeError):
                        receipt(state)
                else:
                    self.assertEqual(receipt(state), json.loads(data))
                    archive.write_bytes(b"changed")
                    with self.assertRaises(RuntimeError):
                        receipt(state)

    def test_refresh_excludes_databases_pvcs_secrets_and_runner_jobs(self):
        spec = importlib.util.spec_from_file_location(
            "telemetry_plan", ROOT / "modules/workloads/refresh.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        plan = module.plan()
        self.assertEqual(len(plan), 4)
        self.assertEqual({r["kind"] for r in plan}, {"Deployment", "ConfigMap"})
        self.assertEqual(
            [r["metadata"]["name"] for r in plan if r["kind"] == "Deployment"],
            ["codex-otel-collector", "tokscale-gateway"],
        )

    def test_split_queues_remain_bounded_and_readable(self):
        collector = yaml.safe_load((ROOT / "modules/workloads/otel.yaml").read_text())
        self.assertEqual(
            set(collector["exporters"]), {"otlphttp/langfuse", "otlphttp/diagnostics"}
        )
        for exporter in collector["exporters"].values():
            queue = exporter["sending_queue"]
            self.assertEqual(
                (queue["sizer"], queue["queue_size"], queue["storage"]),
                ("bytes", 64 * 1024**2, "file_storage"),
            )
        self.assertIn("telemetry", collector["service"])
        self.assertIn("Fixture generation", str(collector["connectors"]))
        self.assertEqual(
            collector["connectors"]["routing/conversations"]["default_pipelines"],
            ["traces/diagnostics"],
        )

    def test_dedicated_token_migration_is_repeatable_and_preserves_original(self):
        from unittest.mock import patch
        from modules.telemetry import usage

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(usage, "STATE", Path(directory)),
        ):
            original = usage.digest()
            dedicated = usage.digest(separate=True)
            self.assertNotEqual(dedicated, original)
            self.assertEqual(dedicated, usage.digest())
            self.assertEqual(
                original,
                hashlib.sha256(
                    (Path(directory) / "usage-token").read_bytes()
                ).hexdigest(),
            )
