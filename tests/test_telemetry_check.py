import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from telemetry_check import submit


class TelemetryCheckTests(unittest.TestCase):
    def test_submit_waits_for_receiver_without_retrying_trace_writes(self):
        payload = {"resourceSpans": []}
        requests = []

        def guest(role, command, data=None, *, timeout=100):
            requests.append((role, command, data, timeout))
            return "" if data is None else '{"partialSuccess":{}}'

        submit(guest, "left", 17444, payload)

        self.assertEqual(len(requests), 2)
        role, probe, data, timeout = requests[0]
        self.assertEqual(role, "left")
        self.assertIsNone(data)
        self.assertEqual(timeout, 40)
        self.assertIn("seq 1 12", probe)
        self.assertIn("http://127.0.0.1:17444/v1/traces", probe)
        self.assertIn("'%{http_code}'", probe)

        role, post, data, _ = requests[1]
        self.assertEqual(role, "left")
        self.assertIn("--data-binary @-", post)
        self.assertEqual(data, json.dumps(payload).encode())


if __name__ == "__main__":
    unittest.main()
