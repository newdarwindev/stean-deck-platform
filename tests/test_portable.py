"""The Steam edition shares approved inputs while preserving independent consoles."""

from io import BytesIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "platform"),
    str(ROOT / "modules/hypervisor"),
    str(ROOT / "modules/desktop"),
]
from lab_profile import load_profile
from fingerprint import fingerprint
import controller
import portable
import placement
import qualify
import ui_packages


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / "state"
        self.state.mkdir()
        self.current = self.home / "src"
        self.profile = "profiles/bazzite.json"
        self.model = load_profile(ROOT / self.profile)

    def source(self, folder):
        (folder / "profiles").mkdir(parents=True)
        shutil.copyfile(ROOT / self.profile, folder / self.profile)
        (folder / "Makefile").write_text("test:\n\t@true\n")

    def register(self):
        self.source(self.current)
        (self.state / "installed-profile").write_text(self.profile)
        for role in self.model["roles"]:
            folder = self.state / role
            folder.mkdir(exist_ok=True)
            (folder / "root.qcow2").write_bytes(b"retain")
        info = {
            "clusterUIDs": {"left": "a", "right": "b"},
            "sourceSHA256": fingerprint(self.current),
        }
        (self.state / "acceptance.json").write_text(json.dumps(info))

    def test_first_install_only_with_no_guest_state(self):
        self.assertEqual(portable.mode(self.state, self.current, self.model), "fresh")
        (self.state / "right").mkdir()
        (self.state / "right/root.qcow2").touch()
        with self.assertRaisesRegex(RuntimeError, "Unaccepted"):
            portable.mode(self.state, self.current, self.model)
        with self.assertRaisesRegex(RuntimeError, "Bazzite"):
            portable.mode(
                self.state, self.current, load_profile(ROOT / "profiles/strix.json")
            )

    def test_protect_portable_legacy_source_and_all_existing_roles(self):
        self.register()
        incoming = self.home / "release"
        self.source(incoming)
        (incoming / "release").touch()
        backup = self.current.with_suffix(".before-managed-viewer")
        before = (self.state / "left/root.qcow2").stat().st_ino
        self.assertEqual(
            portable.install_source(incoming, self.current, self.state, self.profile),
            "refresh",
        )
        self.assertTrue((self.current / "release").is_file())
        self.assertTrue((backup / "Makefile").is_file())
        self.assertEqual((self.state / "left/root.qcow2").stat().st_ino, before)
        (archive,) = (self.state / "receipts").glob("*.json")
        self.assertEqual(
            archive.read_bytes(), (self.state / "acceptance.json").read_bytes()
        )

    def test_local_edits_partial_state_and_topology_changes_are_not_reset(self):
        self.register()
        with (self.current / "Makefile").open("a") as f:
            f.write("# local edit\n")
        with self.assertRaisesRegex(RuntimeError, "local changes"):
            portable.mode(self.state, self.current, self.model)
        self.model["roles"]["left"]["ram"] += 256
        with self.assertRaisesRegex(RuntimeError, "roles"):
            portable.mode(self.state, self.current, self.model)
        (self.state / "left/root.qcow2").rename(self.state / "left/offline")
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            portable.mode(self.state, self.current, self.model)

    def test_wayland_does_not_require_xfwm_or_fake_an_x11_display(self):
        with (
            patch(
                "qualify.output",
                side_effect=[
                    "XDG_SESSION_TYPE=wayland\nWAYLAND_DISPLAY=wayland-1",
                    '["Deck"]',
                ],
            ) as out,
            patch.dict("os.environ", clear=True),
        ):
            self.assertEqual(qualify.desktop(portable=True), ["Deck"])
            self.assertTrue(out.call_args.args[0].endswith("python3"))
        with patch(
            "qualify.output",
            return_value="XDG_SESSION_TYPE=wayland\nWAYLAND_DISPLAY=wayland-1",
        ):
            with self.assertRaisesRegex(RuntimeError, "X11"):
                qualify.desktop()

    def test_resize_is_debounced_and_retries_failed_delivery(self):
        ssh = Mock(return_value=["ssh"])
        size = placement.PortableSize(ssh, 32210)
        with patch("placement.subprocess.Popen") as run:
            size.allocate(None, Mock(width=1, height=1))
            size.sync()
            run.assert_not_called()
            for w, h in ((1280, 800), (1920, 1080), (2560, 1600)):
                size.allocate(None, Mock(width=w, height=h))
                size.sync()
            run.assert_not_called()
            size.sync()
            self.assertTrue(ssh.call_args.args[1].endswith("2560 1600"))
            run.return_value.poll.return_value = None
            size.allocate(None, Mock(width=1365, height=769))
            size.sync()
            run.assert_called_once()
            run.return_value.poll.return_value = 1
            run.return_value.returncode = 1
            size.sync()
            for _ in range(9):
                size.sync()
            self.assertTrue(ssh.call_args.args[1].endswith("1365 769"))
            run.return_value.poll.return_value = 0
            run.return_value.returncode = 0
            size.sync()
            self.assertEqual(size.sent, (1365, 769))
            self.assertEqual(run.call_count, 2)

    def test_only_verified_observe_and_agents_programs_may_be_staged(self):
        file = self.home / "packaged/agents/app"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"reviewed")
        expected = {"packaged/agents/app": ui_packages.digest(file.read_bytes())}
        with (
            patch.object(ui_packages, "files_for", return_value=expected),
            patch.dict("os.environ", {"SDP_PORTABLE_UI": str(self.home)}),
            patch.object(controller, "run") as run,
        ):
            self.assertEqual(controller.portable_ui(), self.home)
            run.assert_not_called()
            with BytesIO() as stream:
                from payload import write_payload

                write_payload(stream, ui_packages.installed_sources(self.home))
                stream.seek(0)
                ui_packages.receive(stream, self.state, expected)
                self.assertEqual(
                    (self.state / "packaged/agents/app").read_bytes(), b"reviewed"
                )
            file.write_bytes(b"unexpected")
            with self.assertRaises(ValueError):
                controller.portable_ui()
            run.assert_not_called()

    def test_portable_image_dependencies_and_ownership(self):
        scripts = ROOT / "modules/desktop"
        ubuntu = (scripts / "ubuntu-packages.sh").read_text().split()
        kali = (scripts / "kali-packages.sh").read_text().split()
        for name in (
            "python3-gi-cairo",
            "gir1.2-vte-2.91",
            "python3-xlib",
            "fonts-noto-color-emoji",
        ):
            self.assertIn(name, ubuntu)
            self.assertIn(name, kali)
        self.assertIn("gir1.2-poppler-0.18", ubuntu)
        self.assertIn(
            '== "$HOME/.config/stean-console"',
            (ROOT / "modules/monitoring/target-session.sh").read_text(),
        )
        self.assertIn("--first-boot", (scripts / "wire.py").read_text())
        self.assertIn(
            "Images(STATE, PROFILE, build=True)",
            (ROOT / "modules/hypervisor/deploy.py").read_text(),
        )
