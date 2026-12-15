"""Run real Codex on both guests and follow its replies and usage."""

import argparse
import fcntl
import os
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

PROBE = Path(__file__).with_name("guest_telemetry.py")
RUNNER = PROBE.parents[1] / "modules/telemetry/mock_turn.py"
SCENARIOS = {
    "left": ("pinball-arcade", "penguin-library"),
    "right": ("starlight-pier", "bubble-greenhouse"),
}
MOCK_JOURNAL = "sudo journalctl -u stean-mock-llm --no-pager"
RESPONSE_POST = re.compile(
    r'^127\.0\.0\.1 .* "POST /v1/responses HTTP/[\d.]+" (\d{3}) '
    r"\S+ fixture=([a-z0-9-]+) phase=(tool|reply) call=(call_[0-9a-f]+)$"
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
                    "fixture": match[2],
                    "phase": match[3],
                    "callId": match[4],
                    "timestampUnixUs": int(record["__REALTIME_TIMESTAMP"]),
                }
            )
    return requests


def mock_llm(guest, progress=lambda message: None):
    progress("left: waiting for the conversation and usage services")
    guest(
        "left",
        "for service in langfuse-web langfuse-worker tokscale-gateway; do "
        "sudo kubectl -n stean rollout status deploy/$service --timeout=150s >/dev/null; "
        "done",
        timeout=460,
    )
    previous = json.loads(
        guest("left", "sudo python3 - --mock-usage", PROBE.read_bytes())
    )
    turns = {}
    for role, scenarios in SCENARIOS.items():
        progress(
            f"{role}: running two Codex turns against the loopback Responses fixture"
        )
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
                "/usr/bin/python3 - " + shlex.join(scenarios),
                RUNNER.read_bytes(),
                timeout=470,
            )
        )
        assert turn["guest"] == role
        assert tuple(record["fixture"] for record in turn["turns"]) == scenarios
        # A live interactive fixture may overlap this acceptance run.
        # Verify every request bearing either of our unique call IDs.
        tags = {record["callId"] for record in turn["turns"]}
        requests = [
            request
            for request in mock_requests(guest, role, cursor)
            if request["callId"] in tags
        ]
        expected = [
            (200, record["fixture"], phase, record["callId"])
            for record in turn["turns"]
            for phase in ("tool", "reply")
        ]
        assert [
            (request["status"], request["fixture"], request["phase"], request["callId"])
            for request in requests
        ] == expected, (role, requests)
        for record in turn["turns"]:
            record["mockRequests"] = [
                r for r in requests if r["callId"] == record["callId"]
            ]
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
    # The transcript goes over stdin, never in ps output or a subprocess exception.
    source = b"__name__ = 'stean_mock_verifier'\n" + PROBE.read_bytes() + b"\n"
    source += f"print(json.dumps(mock_turns({turns!r}, {previous!r})))\n".encode()
    return json.loads(guest("left", "sudo python3 -", source, timeout=180))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Verify Stean’s interactive footer on the priced Strix project",
    )
    args = parser.parse_args()
    sys.path.insert(0, str(args.checkout / "modules/hypervisor"))
    from guest import PROFILE, STATE, ssh

    def remote(role, command, data=None, *, timeout=100):
        result = ssh(
            PROFILE["roles"][role]["ssh"],
            "set -eu\ncd /\n" + command,
            input=data,
            stdout=subprocess.PIPE,
            timeout=timeout,
        )
        return result.stdout.decode().strip()

    os.umask(0o077)
    with (STATE / "simulate-codex.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.interactive:
            probe = PROBE.with_name("guest_interactive.py").read_bytes()
            report = {}
            for role in ("left", "right"):
                result = json.loads(
                    remote(role, "sudo -Hu operator python3 -B -", probe, timeout=220)
                )
                assert result["role"] == role
                report[role] = result
        else:
            report = mock_llm(
                remote, lambda message: print(message, file=sys.stderr, flush=True)
            )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
