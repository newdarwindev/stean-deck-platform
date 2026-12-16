"""Exercise session races without starting a desktop or requiring logind."""

import subprocess
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import unittest

from xrdp import ACTIVE

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/target"))
import session_policy


LEGACY = """[Global]
; preserve all comments
KillDisconnected=true
[Sessions]
KillDisconnected=true
DisconnectedTimeLimit=60
IdleTimeLimit=0
Policy=Default
[Other]
foo=1
"""


class Session(unittest.TestCase):
    def test_disappearing_ssh_and_inactive_graphical_logins_are_skipped(self):
        stub = r"""
set -eu
loginctl() {
    case "$1" in
        list-sessions) for id in 1 2 3 4 5; do echo "$id 1001 operator"; done ;;
        show-session)
            case "$2" in
                1) return 1 ;;
                2) printf 'Display=:7\nService=sshd\nState=active\n' ;;
                3) printf 'Display=:8\nService=xrdp-sesman\nState=closing\n' ;;
                4) printf 'Display=bad\nState=active\nService=xrdp-sesman\n' ;;
                5) printf 'State=active\nDisplay=:10.0\nService=xrdp-sesman\n' ;;
            esac ;;
    esac
}
"""
        for code, want in ((stub, ":10.0"), (stub.replace("4 5;", "4;"), "")):
            output = subprocess.check_output(["sh", "-c", code + ACTIVE], text=True)
            self.assertEqual(output.strip(), want)

    def test_enumeration_failure_is_still_fatal(self):
        probe = "set -eu\nloginctl() { return 2; }\n" + ACTIVE
        self.assertEqual(subprocess.run(["sh", "-c", probe]).returncode, 2)


class Reconnect(unittest.TestCase):
    def test_persistent_sessions_only_rewrite_known_fields(self):
        new = session_policy.policy(LEGACY)
        self.assertEqual(session_policy.policy(new), new)
        self.assertEqual(LEGACY.split("[Sessions]")[0], new.split("[Sessions]")[0])
        self.assertIn("KillDisconnected=false\nDisconnectedTimeLimit=0", new)
        for changed in (
            "Policy=Separate",
            "IdleTimeLimit=45",
            "DisconnectedTimeLimit=30",
            "KillDisconnected=0",
        ):
            field = next(
                row
                for row in LEGACY.splitlines()
                if row.startswith(changed.split("=")[0] + "=")
            )
            with self.assertRaises(ValueError):
                session_policy.policy(LEGACY.replace(field, changed))
        for changed in (
            "",
            "[Global]\n",
            "[Sessions]\n" + LEGACY,
            LEGACY + "[Sessions]\n",
        ):
            with self.assertRaises(ValueError):
                session_policy.policy(changed)

    def test_only_reload_and_revert_on_service_failure(self):
        with (
            tempfile.TemporaryDirectory() as t,
            patch.object(subprocess, "check_output", return_value="yes") as info,
            patch.object(subprocess, "run") as run,
        ):
            path = Path(t) / "sesman.ini"
            backup = Path(t) / "backup"
            path.write_text(LEGACY)
            path.chmod(0o644)
            owner = path.stat().st_uid, path.stat().st_gid
            info.return_value = "no"
            with self.assertRaises(ValueError):
                session_policy.apply(path, backup, owner)
            self.assertFalse(backup.exists())
            info.return_value = "yes"
            run.side_effect = [subprocess.CalledProcessError(1, "test"), None]
            with self.assertRaises(subprocess.CalledProcessError):
                session_policy.apply(path, backup, owner)
            self.assertEqual(path.read_text(), LEGACY)
            self.assertEqual(backup.read_text(), LEGACY)
            self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            run.side_effect = None
            run.reset_mock()
            session_policy.apply(path, backup, owner)
            session_policy.apply(path, backup, owner)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(
                run.call_args_list[0].args[0], ["systemctl", "reload", "xrdp-sesman"]
            )
            self.assertEqual(path.read_text(), session_policy.policy(LEGACY))
            self.assertEqual(backup.read_text(), LEGACY)
