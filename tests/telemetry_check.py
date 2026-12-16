"""Generate unique synthetic OTLP input for the deployed collector."""

import json
import shlex
import time
from uuid import uuid4

from guest_telemetry import COUNT_FIELD, MARKER, TIMELINE, TIMELINE_FIELD


def sample(cutoff):
    traces = {
        name: uuid4().hex
        for name in (
            "native",
            "conversation",
            "diagnostics",
            "unknown",
            "old",
            "malformed",
        )
    }
    now = time.time_ns()
    session = str(uuid4())

    def attributes(**values):
        return [
            {
                "key": name,
                "value": {"stringValue": value}
                if isinstance(value, str)
                else {"intValue": str(value)},
            }
            for name, value in values.items()
        ]

    def scoped(scope, key, spans, start=now):
        return {
            "scope": {
                "name": scope,
                "version": "1",
                "attributes": attributes(private=MARKER),
            },
            "spans": [
                {
                    "name": name,
                    "traceId": traces[key],
                    "spanId": uuid4().hex[:16],
                    "kind": 1,
                    "startTimeUnixNano": str(start - 1000000),
                    "endTimeUnixNano": str(start),
                    "attributes": attributes(**{"session.id": session, **fields}),
                    "status": {"code": 2, "message": MARKER},
                }
                for name, fields in spans
            ],
        }

    observation = "langfuse.observation."
    diagnostic = {
        observation + "metadata." + COUNT_FIELD: 7,
        observation + "metadata." + TIMELINE_FIELD: TIMELINE,
        "private": MARKER,
    }
    native = [
        (
            "codex.native.user_message",
            {
                observation + "type": "event",
                observation + "input": "Synthetic native message",
            },
        ),
        (
            "codex.native.assistant_message",
            {
                observation + "type": "event",
                observation + "output": "Synthetic native reply",
            },
        ),
    ]
    return traces, {
        "resourceSpans": [
            {
                "resource": {"attributes": attributes(private=MARKER)},
                "scopeSpans": [
                    scoped("codex.native.conversation", "native", native),
                    scoped(
                        "codex.conversation",
                        "conversation",
                        [
                            (
                                "codex.conversation",
                                {
                                    observation + "type": "generation",
                                    observation + "input": MARKER,
                                },
                            ),
                        ],
                    ),
                    scoped(
                        "codex.native.diagnostics",
                        "diagnostics",
                        [(MARKER, diagnostic)],
                    ),
                    scoped("foreign.scope", "unknown", [(MARKER, diagnostic)]),
                    scoped(
                        "codex.native.diagnostics",
                        "old",
                        [(MARKER, diagnostic)],
                        start=cutoff - 10**9,
                    ),
                    scoped(
                        "codex.native.conversation",
                        "malformed",
                        [
                            (
                                "codex.native.user_message",
                                {observation + "type": "event"},
                            ),
                        ],
                    ),
                ],
            }
        ],
    }


def submit(guest, role, port, payload):
    guest(
        role,
        f"""for attempt in $(seq 1 12); do
    status=$(curl -sS --connect-timeout 1 --max-time 2 -o /dev/null \
        -w '%{{http_code}}' http://127.0.0.1:{port}/v1/traces 2>/dev/null || true)
    if [ "$status" = 405 ]; then exit 0; fi
    sleep 1
done
exit 1""",
        timeout=40,
    )
    result = guest(
        role,
        "curl -fsS --max-time 10 -H 'Content-Type: application/json' "
        f"--data-binary @- http://127.0.0.1:{port}/v1/traces",
        json.dumps(payload).encode(),
    )
    assert not int(json.loads(result).get("partialSuccess", {}).get("rejectedSpans", 0))


def telemetry(guest, verifier):
    cutoff = int(
        guest(
            "left",
            "sudo kubectl -n stean get cm stean-telemetry-policy "
            "-o jsonpath='{.data.start-ns}'",
        )
    )
    central, payload = sample(cutoff)
    submit(guest, "left", 17444, payload)
    central_report = json.loads(
        guest("left", "sudo python3 - " + shlex.quote(json.dumps(central)), verifier)
    )

    replay, payload = sample(cutoff)
    forward = "stean-langfuse-native-tls.service"
    pod_uid = (
        "sudo kubectl -n stean-sources get pods -l app=source "
        "-o jsonpath='{.items[0].metadata.uid}'"
    )
    before = guest("right", pod_uid)
    try:
        guest("left", "sudo systemctl stop " + forward)
        guest(
            "right",
            "! curl -sS --max-time 4 https://left:8443/api/public/ready >/dev/null 2>&1",
        )
        submit(guest, "right", 17445, payload)
        guest(
            "right",
            "sudo kubectl -n stean-sources rollout restart deploy/source && "
            "sudo kubectl -n stean-sources rollout status deploy/source --timeout=50s",
        )
        after = guest("right", pod_uid)
        assert before and after and before != after, "Source collector did not restart"
        guest("right", "sudo systemctl restart stean-source-forward")
    finally:
        guest("left", "sudo systemctl start " + forward)
    guest(
        "left",
        "curl -fsS --retry 10 --retry-all-errors --retry-delay 1 --max-time 4 "
        "https://localhost:8443/api/public/ready >/dev/null",
    )
    replay_report = json.loads(
        guest("left", "sudo python3 - " + shlex.quote(json.dumps(replay)), verifier)
    )
    return {
        "central": central_report,
        "sourceReplay": replay_report,
        "sourcePods": {"before": before, "after": after},
        "futureOnlyStartNs": cutoff,
    }
