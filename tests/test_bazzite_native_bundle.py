"""Package only the allowlisted physical Deck control files, without touching the host."""

import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
