"""Emit a synthetic turn with linked tool activity and record the local CLI fixture."""

import datetime as dt
import json
from pathlib import Path
import socket
import time
import urllib.error
import urllib.request
import uuid


def trace_payload(host, trace, turn, child, label, now, environment="codex-cli-direct"):
    session = "session-" + host
    generation = uuid.uuid5(uuid.NAMESPACE_URL, trace + "/generation").hex[:16]
    call_id = "call-" + child

    def attr(k, v):
        if isinstance(v, int):
            return {"key": k, "value": {"intValue": str(v)}}
        return {
            "key": k,
            "value": {"stringValue": v if isinstance(v, str) else json.dumps(v)},
        }

    prompt = [{"role": "user", "content": "Summarize the fixture"}]
    reply = [{"role": "assistant", "content": "The isolated fixture is ready."}]
    args = {"path": "sample.txt"}
    call = {
        "id": call_id,
        "function": {"name": "fixture-read", "arguments": json.dumps(args)},
    }

    def span(name, identifier, kind, data, result, begin, end, parent=None, **metadata):
        values = {
            "langfuse.environment": environment,
            "langfuse.observation.type": kind,
            "session.id": session,
            "codex.host": host,
            "codex.directory": "/lab/demo",
            "codex.model": "stean-fixture-model",
            "codex.turn_id": turn,
            "langfuse.trace.name": label,
            "langfuse.observation.input": data,
            "langfuse.observation.output": result,
            **metadata,
        }
        return dict(
            traceId=trace,
            spanId=identifier,
            name=name,
            kind=1,
            startTimeUnixNano=str(now + begin),
            endTimeUnixNano=str(now + end),
            attributes=[attr(k, v) for k, v in values.items()],
            **({"parentSpanId": parent} if parent else {}),
        )

    spans = [
        span(
            "Codex Turn",
            turn,
            "span",
            prompt,
            reply,
            -10000000,
            0,
            **{
                "codex.session_turns": 1,
                "codex.session_completed_turns": 1,
                "codex.session_tokens": 16,
                "codex.session_input_tokens": 12,
                "codex.session_output_tokens": 4,
                "codex.step_index": 1,
                "codex.reasoning_effort": "fixture",
                "codex.tool_call_count": 1,
            },
        ),
        span(
            "Fixture generation",
            generation,
            "generation",
            prompt,
            [{"role": "assistant", "tool_calls": [call]}],
            -9000000,
            -1000000,
            turn,
            **{
                "langfuse.observation.model.name": "stean-fixture-model",
                "langfuse.observation.usage_details": {
                    "input": 12,
                    "output": 4,
                    "total": 16,
                },
            },
        ),
        span(
            "fixture-read",
            child,
            "tool",
            args,
            {"content": "sample ready"},
            -7000000,
            -2000000,
            generation,
            **{"codex.call_id": call_id, "codex.tool_name": "fixture-read"},
        ),
    ]
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        attr("service.name", "codex-fixture-" + host),
                        attr("deployment.environment.name", environment),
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


def deliver(request):
    """Allow for cold-start/refused connections and a lost acknowledgement.

    Reuse the bytes, trace ID and span IDs. One successful delivery writes one
    local token event, including when systemd starts us during a rollout.
    """
    deadline = time.monotonic() + 45
    for attempt in range(15):
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                if response.status != 200:
                    raise RuntimeError("OTLP intake failed")
                body = response.read(16384)
                if body and (json.loads(body).get("partialSuccess") or {}).get(
                    "rejectedSpans"
                ) not in (None, 0, "0"):
                    raise RuntimeError("OTLP intake rejected fixture spans")
            return
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            reason = getattr(error, "reason", error)
            retryable = isinstance(
                reason, (ConnectionRefusedError, ConnectionResetError, TimeoutError)
            )
            if isinstance(error, urllib.error.HTTPError):
                retryable = error.code in (429, 502, 503, 504)
            if not retryable or attempt == 14 or time.monotonic() + 2 >= deadline:
                raise
            time.sleep(2)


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
    deliver(request)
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
