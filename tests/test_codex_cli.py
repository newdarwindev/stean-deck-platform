"""Pinned guests and the viewer must work from ordinary terminal prompts."""

import hashlib
import json
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop"))
import codex_cli as cli

sys.path.insert(0, str(cli.ROOT / "modules/telemetry"))
import mock_tracing as tracing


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

    def test_both_interactive_guests_use_the_same_trusted_stop_hook(self):
        home = Path("/home/operator")
        env = {
            "LANGFUSE_SECRET_KEY": "unrelated",
            "LANGFUSE_BASE_URL": "https://example.org",
            "TERM": "xterm",
        }
        with patch.object(tracing, "enrolled", return_value=True):
            for guest in ("left", "right"):
                for args in ([], ["agents"], ["resume", "example"]):
                    flags, launch = cli.tracing(args, guest, home, env)
                    command = cli.target(args, flags)
                    self.assertEqual(command.count("features.hooks=true"), 1)
                    self.assertNotIn("--disable", command)
                    for item in tracing.overrides(guest):
                        self.assertIn(item, command)
                    self.assertIn(tracing.HOOK_HASH, " ".join(flags))
                    self.assertIn(tracing.CONTENT_HASH, " ".join(flags))
                    self.assertNotIn("LANGFUSE_SECRET_KEY", launch)
                    self.assertNotIn("LANGFUSE_BASE_URL", launch)
                    self.assertNotIn("LANGFUSE_CODEX_FAIL_ON_ERROR", launch)
                    self.assertEqual(launch["TERM"], "xterm")
                    self.assertEqual(launch["TRACE_TO_LANGFUSE"], "true")
                    self.assertEqual(
                        json.loads(launch["LANGFUSE_CODEX_METADATA"])["codex.host"],
                        guest,
                    )
            for args in (
                ["--version"],
                ["plugin", "list"],
                ["--no-daemon", "exec"],
                ["agents", "--help"],
            ):
                self.assertEqual(cli.tracing(args, "right", home, env), ([], env))
            for guest, account in (("viewer", home), ("left", Path("/home/deck"))):
                self.assertEqual(cli.tracing([], guest, account, env), ([], env))
        with patch.object(tracing, "enrolled", return_value=False):
            self.assertEqual(cli.tracing([], "left", home, env), ([], env))

    def test_hook_can_find_pinned_node_even_with_sudo_path(self):
        for path in (
            "",
            "/usr/sbin:/usr/bin:/sbin:/bin",
            "/home/operator/bin:/usr/local/bin",
        ):
            env = tracing.trace_env("left", "/home/operator", {"PATH": path})
            self.assertTrue(env["PATH"].startswith("/usr/local/bin:/usr/bin:/bin"))
            self.assertEqual(env["PATH"].count("/usr/local/bin"), 1)
            self.assertNotIn("", env["PATH"].split(":"))
            self.assertTrue(
                set(filter(None, path.split(":"))) <= set(env["PATH"].split(":"))
            )

    def test_tracing_cannot_follow_a_different_project(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            project = home / ".codex/langfuse.json"
            project.parent.mkdir()
            self.assertFalse(tracing.enrolled(home, {}))
            config = dict(
                enabled=False,
                environment="codex-cli-direct",
                base_url="https://left:8443",
                public_key="sample",
                secret_key="sample",
            )
            project.write_text(json.dumps(config))
            project.chmod(0o600)
            self.assertTrue(tracing.enrolled(home, {}))
            for env in ({"CODEX_HOME": root}, {"TRACE_TO_LANGFUSE": "false"}):
                self.assertFalse(tracing.enrolled(home, env))
            project.chmod(0o640)
            self.assertFalse(tracing.enrolled(home, {}))
            project.chmod(0o600)
            for patch_values in (
                dict(base_url="https://example.org"),
                dict(secret_key=""),
                dict(environment="other"),
            ):
                project.write_text(json.dumps({**config, **patch_values}))
                self.assertFalse(tracing.enrolled(home, {}))
            project.write_text("{")
            self.assertFalse(tracing.enrolled(home, {}))
            project.rename(home / "elsewhere")
            project.symlink_to(home / "elsewhere")
            self.assertFalse(tracing.enrolled(home, {}))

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
