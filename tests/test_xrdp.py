"""Exercise session races without starting a desktop or requiring logind."""

import subprocess
import unittest

from xrdp import ACTIVE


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
