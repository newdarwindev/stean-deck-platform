"""End-to-end shape of the interactive loopback directory and view controls."""

import json
from pathlib import Path
import shlex
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1] / "modules/telemetry"
sys.path.insert(0, str(BASE))
import mock_dash
from mock_llm import turn_request, response, FIXTURES
from mock_prompts import contents


def reply(text):
    fixture, _, phase = turn_request(text)
    if phase != "direct":
        raise AssertionError("Expected a single, direct reply")
    return fixture["reply"]


def follow(prompt, tag, output):
    return turn_request(
        [
            {"role": "user", "content": prompt},
            {"type": "function_call_output", "call_id": tag, "output": output},
        ]
    )


class TestDirectory(unittest.TestCase):
    def test_directory_and_all_lists_match_the_shipped_catalog(self):
        index = reply("..")
        groups = contents(FIXTURES)
        for key, names in groups.items():
            self.assertIn(f".{key} list", index)
            self.assertGreaterEqual(len(names), 30)
            listing = reply(f".{key} list")
            for name in names:
                self.assertIn(f".{key} {name}`", listing)
                self.assertIn(name, index)
        self.assertEqual(len(groups["dash"]), 30)
        self.assertEqual(len(groups["card"]), 96)
        self.assertEqual(reply(".hi 1"), reply("hi"))
        self.assertEqual(
            turn_request(".card starlight-pier"), turn_request("[stean:starlight-pier]")
        )

    def test_unknowns_and_special_characters_never_trigger_an_action(self):
        for prompt in (
            ".dash report; id",
            ".dash ../report",
            ".dash report\nother",
            ".dash status $PWD",
            ".dash [stean:starlight-pier]",
            ".dash non-existent",
            ".dash agents extra",
        ):
            self.assertNotIn("function_call", reply(prompt))
        for prompt in (
            "!js",
            "/help",
            "@file",
            "describe .dash report",
            "[stean:dash-agents]",
        ):
            with self.assertRaises(ValueError):
                turn_request(prompt)

    def test_verified_local_actions_are_role_specific(self):
        for guest in ("left", "right"):
            with patch("mock_llm.socket.gethostname", return_value=guest):
                for name in mock_dash.ACTIONS:
                    prompt = f".dash {name}"
                    if not mock_dash.enabled(name, guest):
                        self.assertIn("matching guest", reply(prompt))
                        continue
                    item, tag, phase = turn_request(prompt)
                    self.assertEqual(phase, "tool")
                    raw = response(item, tag, phase)[0]["output"][0]["arguments"]
                    self.assertEqual(
                        shlex.split(json.loads(raw)["cmd"])[1:],
                        [str(BASE / "mock_dash.py"), name],
                    )
                    success = f"Output:\nSTEAN-VIEW {name} {guest} 2 956x772\n"
                    done = follow(prompt, tag, success)
                    self.assertIn("Workspace 2", done[0]["reply"])
                    self.assertEqual(done[-1], "reply")
                    with self.assertRaises(ValueError):
                        follow(prompt, "forged", success)
                    for wrong in (
                        "private details",
                        success + "unexpected",
                        success.replace("956", "xx"),
                    ):
                        msg = follow(prompt, tag, wrong)[0]["reply"]
                        self.assertIn("Could not confirm", msg)
                        self.assertNotIn("private", msg)

    def test_unenrolled_and_cross_guest_actions_never_touch_the_display(self):
        for name in ("k9s", "logs", "else", ""):
            with self.assertRaises(ValueError):
                mock_dash.Desktop("left", {}).show(name)
        with patch("mock_dash.getpass.getuser", return_value="another"):
            with self.assertRaises(ValueError):
                mock_dash.local_display()
        with self.assertRaises(TimeoutError):
            mock_dash.wait_for(lambda: False, seconds=0)
