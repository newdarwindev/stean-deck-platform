"""Protected host log maintenance must retain the entire original."""

from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/hypervisor"))
from private_logs import prepare, restrict_retained


class Logs(unittest.TestCase):
    def test_verify_rotate_without_copying_or_truncating(self):
        with tempfile.TemporaryDirectory() as root:
            log = Path(root) / "serial.log"
            original = b"initial\n\0" * 37
            log.write_bytes(original)
            log.chmod(0o664)
            info = log.stat()
            self.assertIsNone(prepare(log, len(original) + 1))
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
            archived = prepare(log, len(original))
            self.assertFalse(log.exists())
            self.assertEqual(archived.stat().st_ino, info.st_ino)
            self.assertEqual(archived.stat().st_mtime_ns, info.st_mtime_ns)
            self.assertEqual(archived.read_bytes(), original)
            self.assertEqual(archived.suffix, "." + sha256(original).hexdigest())
            log.write_bytes(original)
            self.assertNotEqual(prepare(log, 1), archived)
            self.assertEqual(archived.read_bytes(), original)

    def test_unverified_or_shared_data_stays_in_place(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "workspace-events.jsonl"
            path.write_bytes(b"abc")
            with patch("private_logs.digest", side_effect=("abc", "def")):
                with self.assertRaises(RuntimeError):
                    prepare(path, 1)
            link = Path(root) / "serial.log"
            link.symlink_to(path)
            with self.assertRaises(OSError):
                prepare(link, 1)
            self.assertEqual(path.read_bytes(), b"abc")

    def test_running_installation_only_tightens_permissions(self):
        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            log = state / "left" / "serial.log"
            log.parent.mkdir()
            log.write_bytes(b"old")
            with log.open("ab") as writer:
                restrict_retained(state, ["left", "right"])
                writer.write(b"new")
            self.assertEqual(log.read_bytes(), b"oldnew")
            self.assertEqual(log.stat().st_mode & 0o777, 0o600)
            self.assertFalse((state / "right").exists())
