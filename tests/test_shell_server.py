"""A transport must join a user-owned tmux server, never replace one."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

TARGET = Path(__file__).resolve().parents[1] / "modules/desktop/target"
sys.path.insert(0, str(TARGET))
from shell_server import existing_pid


@unittest.skipUnless(shutil.which("tmux"), "tmux required")
class ShellTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.command = [shutil.which("tmux"), "-S", str(Path(self.tmp.name) / "s")]
        self.addCleanup(
            subprocess.run,
            [*self.command, "kill-server"],
            capture_output=True,
            timeout=3,
        )

    def test_client_does_not_race_server_creation(self):
        self.assertIsNone(existing_pid(self.command))
        client = subprocess.run(
            [*self.command, "-N", "new-session", "-d", "-s", "terminal", "sleep 15"],
            capture_output=True,
            timeout=4,
        )
        self.assertNotEqual(client.returncode, 0)
        self.assertIsNone(existing_pid(self.command))
        self.assertIn("flags=(-N)", (TARGET / "attach-shell").read_text())

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "Linux pidfd required")
    def test_takeover_preserves_previous_shell_until_it_exits(self):
        subprocess.run(
            [
                *self.command,
                "-f",
                "/dev/null",
                "new-session",
                "-d",
                "-s",
                "terminal",
                "sleep 30",
            ],
            check=True,
        )
        previous = existing_pid(self.command)
        self.assertIsNotNone(previous)
        monitor = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "from shell_server import run;import sys;run(sys.argv[1:])",
                *self.command,
            ],
            cwd=TARGET,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        try:
            time.sleep(0.4)
            self.assertIsNone(monitor.poll())
            self.assertEqual(existing_pid(self.command), previous)
            subprocess.run([*self.command, "kill-server"], check=True)
            for _ in range(40):
                if existing_pid(self.command) == monitor.pid:
                    break
                time.sleep(0.1)
            self.assertEqual(existing_pid(self.command), monitor.pid)
        finally:
            monitor.terminate()
            monitor.wait(timeout=5)
