"""Run real Codex on both guests and follow its replies and usage."""

import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

PROBE = Path(__file__).with_name("guest_telemetry.py")
RUNNER = PROBE.parents[1] / "modules/telemetry/mock_turn.py"
SCENARIOS = {
    "left": ("summary", "The isolated Stean fixture is ready."),
    "right": ("ready", "STEAN_FIXTURE_READY"),
}
MOCK_JOURNAL = "sudo journalctl -u stean-mock-llm --no-pager"
RESPONSE_POST = re.compile(
    r'^127\.0\.0\.1 .* "POST /v1/responses HTTP/[\d.]+" (\d{3}) '
)


def mock_requests(guest, role, cursor):
    journal = guest(
        role, f"{MOCK_JOURNAL} -o json --after-cursor {shlex.quote(cursor)}"
    )
    requests = []
    for line in journal.splitlines():
        record = json.loads(line)
        match = RESPONSE_POST.match(record.get("MESSAGE", ""))
        if match:
            requests.append(
                {
                    "method": "POST",
                    "path": "/v1/responses",
                    "status": int(match[1]),
                    "timestampUnixUs": int(record["__REALTIME_TIMESTAMP"]),
                }
            )
    return requests


def mock_llm(guest, progress=lambda message: None):
    previous = json.loads(
        guest("left", "sudo python3 - --mock-usage", PROBE.read_bytes())
    )
    turns = {}
    for role, (scenario, expected) in SCENARIOS.items():
        progress(f"{role}: running two Codex turns against the loopback Responses fixture")
        guest(
            role,
            "systemctl is-active --quiet stean-mock-llm; "
            """ss -ltnH 'sport = :17601' | awk '{print $4}' | grep -Fx 127.0.0.1:17601""",
        )
        guest(
            role,
            "printf '%s  %s\\n' "
            "919d4bf7a1d1c1d66dd18b21439d0e1722a49a78b0a0b7558a461a3960fb7580 "
            "/opt/stean/langfuse-marketplace/plugins/tracing/dist/index.mjs | sha256sum -c",
        )
        cursor = json.loads(guest(role, MOCK_JOURNAL + " -n 1 -o json"))["__CURSOR"]
        turn = json.loads(
            guest(
                role,
                "sudo -Hu operator env PYTHONPATH=/opt/stean/modules/telemetry "
                "/usr/bin/python3 - " + scenario,
                RUNNER.read_bytes(),
                timeout=260,
            )
        )
        assert turn["guest"] == role and turn["reply"] == expected
        requests = mock_requests(guest, role, cursor)
        assert [request["status"] for request in requests] == [200, 200], (role, requests)
        turn["mockRequests"] = requests
        report = json.loads(
            guest(
                role,
                "sudo -Hu operator bash /opt/stean/modules/telemetry/local-usage.sh json",
            )
        )
        row = next(
            row
            for row in report["entries"]
            if row["client"] == "codex" and row["model"] == "gpt-5.5"
        )
        assert row["input"] >= turn["usage"]["input_tokens"]
        assert row["output"] >= turn["usage"]["output_tokens"]
        turns[role] = turn
        guest(role, "sudo systemctl start stean-usage")

    progress("left: verifying the four traces in the guest-hosted Langfuse API")
    args = shlex.join(("--mock-turns", json.dumps([turns, previous])))
    return json.loads(
        guest("left", "sudo python3 - " + args, PROBE.read_bytes(), timeout=180)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", type=Path, default=Path(__file__).resolve().parents[1]
    )
    args = parser.parse_args()
    sys.path.insert(0, str(args.checkout / "modules/hypervisor"))
    from guest import PROFILE, ssh

    def remote(role, command, data=None, *, timeout=100):
        result = ssh(
            PROFILE["roles"][role]["ssh"],
            "set -eu\ncd /\n" + command,
            input=data,
            stdout=subprocess.PIPE,
            timeout=timeout,
        )
        return result.stdout.decode().strip()

    report = mock_llm(remote, lambda message: print(message, file=sys.stderr, flush=True))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
