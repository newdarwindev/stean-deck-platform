"""Emit a synthetic turn with linked tool activity and record the local CLI fixture."""

import datetime as dt
import json
from pathlib import Path
import socket
import time
import urllib.error
import urllib.request
import uuid


def trace_payload(host, trace, turn, child, label, now):
    session = "session-" + host

    def attr(k, v):
        return {"key": k, "value": {"stringValue": v}}

    def span(name, identifier, **fields):
        return dict(
            traceId=trace,
            spanId=identifier,
            name=name,
            kind=1,
            startTimeUnixNano=str(now - 10000000),
            endTimeUnixNano=str(now),
            attributes=[
                attr("langfuse.environment", "codex-cli-direct"),
                attr(
                    "langfuse.observation.type",
                    "tool" if name == "fixture-read" else "span",
                ),
                attr("session.id", session),
                attr("host.name", host),
                attr("codex.cwd", "/lab/demo"),
                attr("langfuse.trace.name", label),
                attr("langfuse.observation.input", "Summarize the fixture"),
                attr("langfuse.observation.output", "The isolated fixture is ready."),
            ],
            **fields,
        )

    spans = [span("Codex Turn", turn), span("fixture-read", child, parentSpanId=turn)]
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        attr("service.name", "codex-fixture-" + host),
                        attr("deployment.environment.name", "codex-cli-direct"),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "codex.conversation", "version": "1"},
                        "spans": spans,
                    }
                ],
            }
        ]
    }


def send():
    host = socket.gethostname().split(".")[0]
    session = "session-" + host
    trace = uuid.uuid4().hex
    req = trace_payload(
        host,
        trace,
        uuid.uuid4().hex[:16],
        uuid.uuid4().hex[:16],
        "Synthetic runner turn · " + host,
        time.time_ns(),
    )
    request = urllib.request.Request(
        "http://127.0.0.1:17445/v1/traces",
        data=json.dumps(req).encode(),
        headers={"Content-Type": "application/json"},
    )
    # The collector's port-forward can start after the first boot timer fires.
    for attempt in range(15):
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                if response.status != 200:
                    raise RuntimeError("OTLP intake failed")
            break
        except urllib.error.URLError as error:
            if attempt == 14 or not isinstance(error.reason, ConnectionRefusedError):
                raise
            time.sleep(2)
    day = dt.datetime.now(dt.timezone.utc)
    directory = Path.home() / ".codex/sessions" / day.strftime("%Y/%m/%d")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ("rollout-fixture-" + host + ".jsonl")

    def event(kind, payload):
        return (
            json.dumps(dict(timestamp=day.isoformat(), type=kind, payload=payload))
            + "\n"
        )

    with path.open("a") as f:
        if path.stat().st_size == 0:
            f.write(
                event(
                    "session_meta",
                    {
                        "id": session,
                        "cwd": "/lab/demo",
                        "originator": "synthetic-lab",
                        "cli_version": "fixture",
                    },
                )
            )
        f.write(event("turn_context", {"model": "stean-fixture-model"}))
        f.write(
            event(
                "event_msg",
                {
                    "type": "token_count",
                    "info": {
                        "last_token_usage": {
                            "input_tokens": 12,
                            "output_tokens": 4,
                            "total_tokens": 16,
                        }
                    },
                },
            )
        )

    receipt = Path.home() / ".local/state/stean/last-source-trace"
    receipt.parent.mkdir(parents=True, exist_ok=True)
    tmp = receipt.with_suffix(".new")
    tmp.write_text(trace)
    tmp.replace(receipt)


if __name__ == "__main__":
    send()
