"""Construct immutable archive and isolated queue-test payloads. No live emitter."""

import json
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

    Reuse the bytes, trace ID and span IDs across retries.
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
