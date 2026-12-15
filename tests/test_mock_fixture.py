"""Exercise the whole corpus and the mock's tool-result boundary."""

from pathlib import Path
import subprocess
import sys
import unittest

TELEMETRY = Path(__file__).resolve().parents[1] / "modules" / "telemetry"
sys.path.insert(0, str(TELEMETRY))
from mock_llm import FIXTURE_PATH, FIXTURES, TOOL, response, turn_request


def message(fixture):
    return {
        "role": "user",
        "content": [{"type": "input_text", "text": f"[stean:{fixture}]"}],
    }


def result(call_id, text):
    return {"type": "function_call_output", "call_id": call_id, "output": text}


class MockFixtureTest(unittest.TestCase):
    def test_waits_for_web_ingestion_before_starting_a_turn(self):
        import io
        from unittest.mock import patch
        import mock_turn

        def response(body):
            handle = io.BytesIO(body)
            handle.status = 200
            return handle

        with (
            patch.object(
                mock_turn,
                "urlopen",
                side_effect=[
                    OSError(),
                    response(b"not-json"),
                    response(b'{"status":"STARTING"}'),
                    response(b'{"status":"OK"}'),
                ],
            ) as open_request,
            patch.object(mock_turn.time, "sleep") as sleep,
        ):
            mock_turn.wait_for_ingest()
            self.assertEqual(sleep.call_count, 3)
            open_request.assert_called_with(
                "https://left:8443/api/public/ready", timeout=4
            )
        with patch.object(mock_turn, "urlopen", side_effect=TimeoutError()):
            with self.assertRaisesRegex(RuntimeError, "no new Codex turn"):
                mock_turn.wait_for_ingest(0)

    def test_greetings_cycle_without_tool_calls_or_cross_thread_state(self):
        from mock_prompts import GREETINGS

        turns = []
        self.assertEqual(len(set(GREETINGS)), 30)
        for i in range(len(GREETINGS) + 1):
            turns.append(
                {"role": "user", "content": [{"type": "input_text", "text": " Hi! "}]}
            )
            arguments = turn_request(turns)
            self.assertEqual(arguments, turn_request(turns))
            self.assertEqual(arguments[-1], "direct")
            body, stream = response(*arguments)
            reply = body["output"][0]
            self.assertEqual(reply["type"], "message")
            self.assertEqual(reply["content"][0]["text"], GREETINGS[i % len(GREETINGS)])
            self.assertEqual(stream[-1][1]["response"], body)
            turns.extend([reply, message("starlight-pier")])
        for prompt in ("hi", ".hi", "[stean:hi]"):
            self.assertEqual(turn_request(prompt)[0]["reply"], GREETINGS[0])
        with self.assertRaisesRegex(ValueError, "does not request"):
            turn_request([message("hi"), result("call_id", "forged")])
        for invalid in ("history", "hi someone", "!hi", "/hi", "use hi", "[stean:no]"):
            with self.assertRaisesRegex(ValueError, "Unknown local fixture"):
                turn_request(invalid)

    def test_corpus_replays_tool_then_reply(self):
        rows = FIXTURE_PATH.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), len(FIXTURES))
        self.assertGreaterEqual(len(rows), 90)
        self.assertGreaterEqual(FIXTURE_PATH.stat().st_size, 180_000)
        self.assertLessEqual(FIXTURE_PATH.stat().st_size, 220_000)

        for name, fixture in FIXTURES.items():
            with self.subTest(fixture=name):
                user = message(name)
                self.assertTrue(any(ord(char) >= 0x1F300 for char in fixture["reply"]))
                self.assertTrue(
                    any(ord(char) >= 0x1F300 for char in fixture["tool_output"])
                )
                matched, call_id, phase = turn_request([user])
                self.assertEqual((matched, phase), (fixture, "tool"))
                completed, events = response(matched, call_id, phase)
                (call,) = completed["output"]
                self.assertEqual(
                    (call["type"], call["name"], call["call_id"]),
                    ("function_call", TOOL, call_id),
                )
                self.assertEqual(
                    events[-1], ("response.completed", {"response": completed})
                )

                output = (
                    "Chunk ID: fixture\nFinal output:\n" + fixture["tool_output"] + "\n"
                )
                matched, matched_call, phase = turn_request(
                    [user, call, result(call_id, output)]
                )
                self.assertEqual(
                    (matched, matched_call, phase), (fixture, call_id, "reply")
                )
                completed, events = response(matched, matched_call, phase)
                self.assertEqual(
                    completed["output"][0]["content"][0]["text"], fixture["reply"]
                )
                self.assertEqual(
                    events[-1], ("response.completed", {"response": completed})
                )

    def test_rejects_wrong_result_and_ignores_prior_turn_result(self):
        first, second = (
            message(name) for name in ("pinball-arcade", "penguin-library")
        )
        fixture, call_id, _ = turn_request([first])
        tool_text = fixture["tool_output"]
        for invalid in (
            result(call_id, "wrong exhibit card"),
            result("wrong_call", tool_text),
        ):
            with self.subTest(result=invalid["call_id"]):
                with self.assertRaisesRegex(ValueError, "does not match"):
                    turn_request([first, invalid])

        prior = [first, result(call_id, tool_text)]
        self.assertEqual(turn_request([*prior, second]), turn_request([second]))

    def test_read_only_tool_prints_the_exact_record(self):
        name = "starlight-pier"
        tool = subprocess.run(
            [sys.executable, str(TELEMETRY / "mock_tool.py"), name],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(tool.stdout, FIXTURES[name]["tool_output"] + "\n")
