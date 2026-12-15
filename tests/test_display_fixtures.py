"""Named fixtures must address the current desktop with no prompt interpolation."""

from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1] / "modules/telemetry"
sys.path.insert(0, str(BASE))
import mock_display as show
from mock_llm import FIXTURES, turn_request, tool_arguments
from mock_prompts import contents


class TestDisplayFixtures(unittest.TestCase):
    def test_each_graphical_entry_invokes_one_named_command(self):
        catalog = contents(FIXTURES)
        commands = [
            ("..pdf", "guide-pdf"),
            ("..html", "guide-html"),
            ("...", "guide-both"),
        ]
        for family in set(show.FAMILIES) & catalog.keys():
            commands.extend(
                (f".{family} {name}", f"{family}-{name}") for name in catalog[family]
            )
        for i in (1, 2, 3):
            commands.append((f".ss orbits {i}", f"ss-orbits-{i}"))
        with patch("mock_llm.socket.gethostname", return_value="left"):
            for prompt, key in commands:
                with self.subTest(key=key):
                    item, tag, phase = turn_request(prompt)
                    self.assertEqual(phase, "tool")
                    self.assertEqual(item["display"], key)
                    self.assertNotIn(key, FIXTURES)
                    args = shlex.split(tool_arguments(item["id"])["cmd"])
                    self.assertEqual(args[1:], [str(BASE / "mock_display.py"), key])

                    def follow(output):
                        done, _, _ = turn_request(
                            [
                                dict(role="user", content=prompt),
                                dict(
                                    type="function_call_output",
                                    call_id=tag,
                                    output=output,
                                ),
                            ]
                        )
                        return done["reply"]

                    receipt = f"STEAN-APP {key} left opened"
                    self.assertIn("Opened on LEFT", follow(receipt))
                    self.assertNotIn("Opened on", follow(receipt + " invalid"))
                    self.assertNotIn(
                        "Opened on", follow(receipt.replace(" left ", " right "))
                    )

    def test_launch_rejects_untrusted_arguments_before_talking_to_tmux(self):
        with patch.object(show, "local_display") as display:
            for key in (
                "game-unlisted",
                "guide-others",
                "ss-orbits-0",
                "ss-orbits-4",
                "game-xvier;id",
                "game-../etc",
                "sh-links",
                "guide-pdf\n",
            ):
                with self.assertRaises(ValueError):
                    show.request(key)
            display.assert_not_called()

    def test_targeted_request_has_no_new_service_or_inherited_environment(self):
        with TemporaryDirectory() as t:
            folder = Path(t)

            def run(argv, **kwargs):
                self.assertEqual(
                    argv[:7], ["tmux", "-N", "-L", "default", "run-shell", "-b", "-t"]
                )
                self.assertEqual(argv[7], "codex-agents:")
                self.assertIn("exec /usr/bin/env -i", argv[-1])
                self.assertNotIn("systemd", argv[-1])
                words = shlex.split(argv[-1])
                token = words[words.index("game-xjump") + 1]
                self.assertRegex(token, r"^[0-9a-f]{32}$")
                (folder / token).write_text("opened")

            with (
                patch.object(show, "runtime", return_value=folder),
                patch.object(
                    show, "local_display", return_value={"XDG_RUNTIME_DIR": t}
                ),
                patch.object(subprocess, "run", side_effect=run),
            ):
                self.assertEqual(show.request("game-xjump"), "opened")
            self.assertFalse(list(folder.iterdir()))

    def test_window_detection_ignores_the_progress_indicator(self):
        class Program:
            pid = 20

            def poll(self):
                return None

        class Overlay:
            pid = 21

        frames = [
            {"main": 0, "progress": 21},
            {"main": 0, "progress": 21, "game": 2},
            {"main": 0, "progress": 21, "game": 2},
        ]
        with (
            patch.object(show, "windows", side_effect=frames),
            patch.object(show.time, "sleep"),
        ):
            self.assertEqual(show.mapped(Program(), {"main": 0}, [Overlay()]), "game")
