"""Pinned guests and the viewer must work from ordinary terminal prompts."""

import hashlib
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop"))
import codex_cli as cli


class LauncherTests(unittest.TestCase):
    def test_interactive_command_uses_the_only_local_model(self):
        for args in ([], ["agents"], ["resume", "example"]):
            command = cli.target(args)
            self.assertEqual(command.count("--no-daemon"), 1)
            self.assertIn('model="gpt-5.5"', command)
            self.assertIn('model_provider="stean_fixture"', command)
            self.assertIn("http://127.0.0.1:17601/v1", " ".join(command))
            self.assertEqual(
                sum("notice.model_migrations" in line for line in command), 1
            )
            self.assertIn('sandbox_mode="workspace-write"', command)
            self.assertIn("sandbox_workspace_write.network_access=true", command)
            self.assertIn('approval_policy="on-request"', command)
            self.assertNotIn("danger-full-access", " ".join(command))
            self.assertEqual(command[-len(args) - 2 :], ["--disable", "hooks", *args])
        for args in (
            ["--no-daemon", "exec", "--json"],
            ["--no-daemon", "plugin", "list"],
        ):
            self.assertEqual(cli.target(args), [str(cli.BINARY), *args])

    def test_selection_and_ssh_args_are_not_shell_fragments(self):
        values = ["a ' \"", " spaces ", "word; touch fake", "$HOME", "x\ny"]
        with patch("codex_cli.subprocess.check_output", return_value="right\n"):
            command = cli.viewer(values, True)
            self.assertIn("-t", command)
            self.assertIn("StrictHostKeyChecking=yes", command)
            self.assertEqual(command[-2], "rdp-right")
            self.assertEqual(
                shlex.split(command[-1]), ["/usr/local/bin/codex", *values]
            )
            self.assertEqual(
                cli.viewer(["--left", "--version"], False)[-2:],
                ["rdp-left", "/usr/local/bin/codex --version"],
            )
        with patch("codex_cli.subprocess.check_output", return_value="-p1000"):
            self.assertEqual(cli.selected(), "left")
        with patch("codex_cli.subprocess.check_output", side_effect=OSError()):
            self.assertEqual(
                cli.viewer(["--right", "--version"], False)[-2], "rdp-right"
            )
            self.assertIn("-T", cli.viewer([], False))

    def test_conserve_original_binary_and_decline_foreign_tools(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(cli, "CODEX_SHA256", hashlib.sha256(b"recorded").hexdigest()),
        ):
            root = Path(tmp)
            path, binary, launcher = (
                root / "codex",
                root / "libexec/codex",
                root / "launcher",
            )
            launcher.write_text("launch")
            path.write_bytes(b"other")
            for role in ("left", "viewer", "host"):
                with self.assertRaises(ValueError):
                    cli.install(role, path, binary, launcher)
                self.assertEqual(path.read_bytes(), b"other")
            path.write_bytes(b"recorded")
            inode = path.stat().st_ino
            for _ in range(2):
                cli.install("right", path, binary, launcher)
                self.assertEqual(binary.stat().st_ino, inode)
                self.assertEqual(path.readlink(), launcher)
            binary.write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                cli.install("right", path, binary, launcher)
            for _ in range(2):
                cli.install("viewer", root / "viewer", binary, launcher)
                self.assertEqual((root / "viewer").readlink(), launcher)
