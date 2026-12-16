"""Each remote Workbench attaches to its Codex tmux session."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "modules/desktop/viewer/remote-ssh-session"


class RemoteSSHSessionTests(unittest.TestCase):
    def test_launches_codex_with_hi_inside_the_managed_tmux_session(self):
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
                self.assertEqual(args[-2], machine)
                self.assertIn("-L stean-shell new-session -d", args[-1])
                self.assertIn("-s codex-workbench -n Codex", args[-1])
                self.assertIn("/usr/local/bin/codex --cd /home/operator hi", args[-1])
                self.assertIn("attach-session -t '=codex-workbench'", args[-1])

    def test_rejects_unknown_remote_targets(self):
        result = subprocess.run(
            ["bash", str(LAUNCHER), "other"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
