"""No live secret or session bus is needed to exercise the recovery policy."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/desktop"), str(ROOT / "modules/desktop/viewer")]
import keyring_state as keyring
import unlock


class KeyringTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.runtime = Path(directory.name)
        self.current = "c1", "a" * 32
        self.ticket = ".".join(self.current)
        self.marker = self.runtime / "stean-unlocked-c1"

    def check(self, request=None, states=(True,), identity=None):
        with (
            patch.object(keyring, "locked", side_effect=states),
            patch.object(keyring, "identity", return_value=identity or self.current),
            patch("subprocess.run") as run,
        ):
            status = keyring.check(request, self.runtime)
            self.assertEqual(run.call_count, int(status == "recovered"))
            return status

    def test_only_active_unlocked_seat_can_request_unlock(self):
        healthy = "Name=deck\nLockedHint=no\nState=active\nType=x11"
        for props in (
            healthy.replace("deck", "other"),
            healthy.replace("no", "yes"),
            healthy.replace("active", "closing"),
            healthy.replace("x11", "tty"),
        ):
            with patch.object(keyring, "read", side_effect=["1", props]):
                self.assertIsNone(keyring.identity())
        for instance in ["", "0" * 32, "other"]:
            with patch.object(keyring, "read", side_effect=["1", healthy, instance]):
                self.assertIsNone(keyring.identity())
        with patch.object(keyring, "identity", return_value=None):
            self.assertEqual(keyring.check(), "no-seat")

    def test_first_unlock_daemon_restart_and_manual_lock(self):
        self.assertEqual(self.check(), "needs " + self.ticket)
        self.assertEqual(self.check(self.ticket, [True, False]), "recovered")
        self.assertEqual(self.marker.read_text().strip(), self.current[1])
        self.assertEqual(self.check(), "manual-lock")
        self.assertEqual(self.check(self.ticket), "manual-lock")
        newer = "c1", "b" * 32
        self.assertEqual(self.check(self.ticket, identity=newer), "changed")
        self.assertEqual(self.check(identity=newer), "needs " + ".".join(newer))
        self.assertEqual(self.check(".".join(newer), [True, False], newer), "recovered")

    def test_legacy_marker_and_already_unlocked_login(self):
        self.marker.touch()
        with patch.object(keyring, "read", side_effect=["date", "1"]):
            self.assertEqual(self.check(), "manual-lock")
        self.marker.write_text("")
        with patch.object(keyring, "read", side_effect=["date", "9999999999"]):
            self.assertEqual(self.check(), "needs " + self.ticket)
        self.assertEqual(self.check(states=[False]), "ready")
        self.assertEqual(self.check(), "manual-lock")

    def test_host_only_sends_stdin_after_valid_request(self):
        secret = self.runtime / "protected"
        secret.write_bytes(b"test-placeholder")
        secret.chmod(0o644)
        transport = Mock()
        self.assertIn("unavailable", unlock.recover(secret, 1, transport))
        transport.assert_not_called()
        secret.chmod(0o600)
        for invalid in [
            "manual-lock",
            "no-seat",
            "ready",
            "needs foo;bad",
            "needs " + self.ticket + "\nrequires",
        ]:
            transport = Mock(return_value=Mock(stdout=invalid.encode()))
            unlock.recover(secret, 1, transport)
            self.assertEqual(transport.call_count, 1)
            self.assertEqual(transport.call_args.kwargs["input"], b"")
        transport = Mock(
            side_effect=[
                Mock(stdout=("needs " + self.ticket).encode()),
                Mock(stdout=b"recovered\n"),
            ]
        )
        self.assertEqual(unlock.recover(secret, 1, transport), "recovered")
        self.assertEqual(transport.call_args.kwargs["input"], secret.read_bytes())
        self.assertNotIn("test-placeholder", transport.call_args.args[1])
