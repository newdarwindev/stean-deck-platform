"""Each remote Workbench starts an interactive Codex with a hello prompt."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "modules/desktop/viewer/remote-ssh-session"


class RemoteSSHSessionTests(unittest.TestCase):
    def test_launches_codex_interactively_with_hi_for_each_guest(self):
        for machine in ("rdp-left", "rdp-right"):
            with self.subTest(machine=machine), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                capture = folder / "args"
                fake_ssh = folder / "ssh"
                fake_ssh.write_text(
                    "#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$SSH_CAPTURE\"\n"
                )
                fake_ssh.chmod(0o755)
                env = os.environ | {
                    "PATH": str(folder) + os.pathsep + os.environ["PATH"],
                    "SSH_CAPTURE": str(capture),
                }
                subprocess.run(
                    ["bash", str(LAUNCHER), machine],
                    check=True,
                    env=env,
                    stdout=subprocess.DEVNULL,
                )
                args = capture.read_text().splitlines()
                self.assertIn("-t", args)
                self.assertEqual(args[-3:], [machine, "/usr/local/bin/codex", "hi"])


if __name__ == "__main__":
    unittest.main()
