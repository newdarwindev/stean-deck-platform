"""Package only the allowlisted physical Deck control files, without touching the host."""

import importlib.util
import io
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "deck_bundle", ROOT / "modules/monitoring/bazzite-native-controls/bundle.py"
)
bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)


class BazziteNativeBundle(unittest.TestCase):
    def test_clean_staging_reproduces_every_member_without_host_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / "one", root / "two"
            self.assertEqual(bundle.build(first), bundle.build(second))
            staged = bundle.verify(first)
            self.assertEqual(staged, bundle.verify(second))
            self.assertEqual((first / bundle.ARCHIVE).read_bytes(), staged[bundle.ARCHIVE])
            with ZipFile(io.BytesIO(staged[bundle.ARCHIVE])) as archive:
                self.assertEqual(archive.namelist(), sorted(bundle.EXTENSION_FILES))
                for name in archive.namelist():
                    self.assertEqual(archive.read(name), (bundle.NATIVE / name).read_bytes())
            manifest = json.loads(staged["manifest.json"])
            self.assertEqual(manifest["gnome_extension_version"], 10)
            self.assertEqual(manifest["scope"], "native-controls-only")
            self.assertEqual(set(staged), {
                bundle.ARCHIVE, "manifest.json", "native/panel.py",
                "controller/deck-screen-toggle.py", "controller/install.sh",
                "controller/deck-screen-toggle.service.in",
            })
            self.assertNotIn(str(root), staged["manifest.json"].decode())

    def test_unexpected_file_tamper_or_symlink_are_not_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = root / "bundle"
            bundle.build(result)
            with self.assertRaises(FileExistsError):
                bundle.build(result)
            unexpected = result / "extra"
            unexpected.write_text("not staged")
            with self.assertRaisesRegex(ValueError, "inventory"):
                bundle.verify(result)
            unexpected.unlink()
            helper = result / "native/panel.py"
            helper.write_text("modified")
            with self.assertRaisesRegex(ValueError, "byte mismatch"):
                bundle.verify(result)
            helper.unlink()
            helper.symlink_to(bundle.OUTPUTS["native/panel.py"])
            with self.assertRaisesRegex(ValueError, "symlink"):
                bundle.verify(result)

    def test_missing_endpoint_or_unreviewed_dependencies_are_not_packaged(self):
        read = bundle.read_file
        for target, needle, replacement, message in (
            ("extension.js", b'<method name="ToggleWorkstation">', b'<method name="WrongMethod">', "endpoint"),
            ("panel.py", b"", b"# modified helper\n", "trusted fingerprint"),
            ("deck-screen-toggle.py", b"", b"# unreviewed observer\n", "qualified source"),
            ("deck-screen-toggle.service.in", b"ProtectSystem=strict", b"ProtectSystem=no", "qualified source"),
            ("install.sh", b"", b"# unreviewed installer\n", "qualified source"),
        ):
            with self.subTest(target=target):
                def modify(path):
                    data = read(path)
                    if path.name == target:
                        data = data.replace(needle, replacement, 1)
                    return data
                with patch.object(bundle, "read_file", side_effect=modify):
                    with self.assertRaisesRegex(ValueError, message):
                        bundle.bundle()

    def test_rollback_needs_the_matching_helper_even_when_renderer_is_restored(self):
        def helper_matches(renderer, helper):
            pin = re.findall(rb"(?m)^const HELPER_SHA = '([0-9a-f]{64})';$", renderer)
            return pin == [bundle.sha256(helper).encode("ascii")]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            staged = root / "bundle"
            bundle.build(staged)
            payload = bundle.verify(staged)
            with ZipFile(io.BytesIO(payload[bundle.ARCHIVE])) as archive:
                renderer = archive.read("extension.js")
            helper = payload["native/panel.py"]
            observer = payload["controller/deck-screen-toggle.py"]
            old_helper = helper + b"\n# synthetic previous revision\n"
            new_pin = b"const HELPER_SHA = '" + bundle.sha256(helper).encode("ascii") + b"';"
            old_pin = b"const HELPER_SHA = '" + bundle.sha256(old_helper).encode("ascii") + b"';"
            old_renderer = renderer.replace(new_pin, old_pin, 1)

            files = {
                root / "extension.js": (old_renderer, renderer, 0o644),
                root / "panel.py": (old_helper, helper, 0o700),
                root / "deck-screen-toggle.py": (observer + b"\n# old observer\n", observer, 0o755),
            }
            for path, (old, new, mode) in files.items():
                path.write_bytes(old)
                path.chmod(mode)
            snapshot = {path: (path.read_bytes(), stat.S_IMODE(path.stat().st_mode)) for path in files}
            for path, (_, new, _) in files.items():
                path.write_bytes(new)
            self.assertTrue(helper_matches((root / "extension.js").read_bytes(), (root / "panel.py").read_bytes()))

            for path in [root / "extension.js", root / "deck-screen-toggle.py"]:
                path.write_bytes(snapshot[path][0])
            self.assertFalse(helper_matches((root / "extension.js").read_bytes(), (root / "panel.py").read_bytes()))

            path = root / "panel.py"
            path.write_bytes(snapshot[path][0])
            path.chmod(snapshot[path][1])
            self.assertTrue(helper_matches((root / "extension.js").read_bytes(), path.read_bytes()))
            self.assertEqual({p: (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in files}, snapshot)

    def test_cli_build_verify_does_not_install_and_rejects_changed_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = root / "requested bundle"
            cli = [sys.executable, str(bundle.NATIVE / "bundle.py")]
            build = subprocess.run([*cli, "build", str(result)], capture_output=True, check=True)
            verify = subprocess.run([*cli, "verify", str(result)], capture_output=True, check=True)
            self.assertEqual(build.stdout, verify.stdout)
            self.assertEqual(set(p.name for p in root.iterdir()), {result.name})
            (result/"controller/install.sh").chmod(0o600)
            bad = subprocess.run([*cli, "verify", str(result)], capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn(b"mode mismatch", bad.stderr)


if __name__ == "__main__":
    unittest.main()
