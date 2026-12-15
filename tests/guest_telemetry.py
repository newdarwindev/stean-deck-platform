"""Qualify project isolation using records persisted by the real Langfuse API."""

import base64
from datetime import datetime
import json
import re
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ORIGIN = "https://localhost:8443"
MARKER = "stean-private-telemetry-marker"
COUNT_FIELD = "codex.native.diagnostic.event_count"
TIMELINE_FIELD = "codex.native.diagnostic.timeline_json"
TIMELINE = '[{"name":"codex.turn_ttft","duration_ms":123}]'


def credential(name):
    value = subprocess.check_output(
        [
            "kubectl",
            "-n",
            "stean",
            "get",
            "secret",
            name,
            "-o",
            "jsonpath={.data.authorization}",
        ]
    )
    return base64.b64decode(value).decode()


def read(token, path):
    request = Request(ORIGIN + path, headers={"Authorization": token})
    with urlopen(request, timeout=6) as response:
        return json.load(response)["data"]


def observations(token, trace):
    query = urlencode(
        {
            "traceId": trace,
            "fields": "core,basic,io,metadata,trace_context",
        }
    )
    return read(token, "/api/public/v2/observations?" + query)


def verify(traces):
    conversation = credential("otel-project")
    diagnostic = credential("otel-diagnostics")
    assert conversation != diagnostic
    projects = {}
    for name, token in (("conversations", conversation), ("diagnostics", diagnostic)):
        (project,) = read(token, "/api/public/projects")
        projects[name] = project["id"]
    assert len(set(projects.values())) == 2

    for attempt in range(20):
        native = observations(conversation, traces["native"])
        standard = observations(conversation, traces["conversation"])
        diagnostics = observations(diagnostic, traces["diagnostics"])
        unknown = observations(diagnostic, traces["unknown"])
        if native and standard and diagnostics and unknown:
            break
        if attempt == 19:
            raise RuntimeError(
                "Missing routed records: "
                + str(
                    {
                        "native": bool(native),
                        "conversation": bool(standard),
                        "diagnostics": bool(diagnostics),
                        "unknown": bool(unknown),
                    }
                )
            )
        time.sleep(2)

    assert {row["name"] for row in native} == {
        "codex.native.user_message",
        "codex.native.assistant_message",
    }
    assert "Synthetic native message" in json.dumps(native)
    assert len(standard) == 1 and standard[0]["name"] == "codex.conversation"
    assert MARKER not in json.dumps(standard), "Generation input survived filtering"
    for rows in (diagnostics, unknown):
        assert len(rows) == 1 and rows[0]["name"] == "codex.operation"
        assert MARKER not in json.dumps(rows), (
            "Diagnostic private marker reached Langfuse"
        )
    assert diagnostics[0]["metadata"].get(TIMELINE_FIELD) == json.loads(TIMELINE)
    assert TIMELINE_FIELD not in json.dumps(unknown)
    assert COUNT_FIELD in json.dumps(diagnostics) and COUNT_FIELD not in json.dumps(
        unknown
    )
    assert (
        diagnostics[0]["metadata"].get(COUNT_FIELD) == 7
        or diagnostics[0]["metadata"].get(COUNT_FIELD) == "7"
    ), "The native diagnostic counter did not retain its value"
    for name in ("diagnostics", "unknown", "old", "malformed"):
        assert not observations(conversation, traces[name]), name
    for name in ("native", "conversation", "old", "malformed"):
        assert not observations(diagnostic, traces[name]), name
    return {"projects": projects, "traceIds": traces, "diagnosticEventCount": 7}


def mock_usage():
    command = [
        "kubectl",
        "-n",
        "stean",
        "exec",
        "sts/tokscale-postgres",
        "--",
        "psql",
        "-U",
        "tokscale",
        "-Atc",
        """select coalesce(jsonb_object_agg(display_name, tokens), '{}'::jsonb)
           from (select d.display_name, jsonb_build_object(
                    'input', coalesce(sum((b.source_breakdown::jsonb #>>
                        '{codex,models,gpt-5.5,input}')::bigint),0),
                    'output', coalesce(sum((b.source_breakdown::jsonb #>>
                        '{codex,models,gpt-5.5,output}')::bigint),0)) tokens
                 from submitted_devices d
                 join users u on u.id=d.user_id
                 left join daily_breakdown b on d.id=b.submitted_device_id
                 where u.username='stean-fixture'
                 group by d.display_name) totals""",
    ]
    return json.loads(subprocess.check_output(command))


def unbox_object(value):
    return json.loads(value) if isinstance(value, str) else value


def fixture_stdout(value):
    return re.split(r"\n(?:Final output|Output):\n", value, maxsplit=1)[-1].rstrip("\n")


def fixture_observations(record, root, rows):
    trace_id = root["traceId"]
    children = [row for row in rows if row["traceId"] == trace_id and row["id"] != root["id"]]
    assert all(row["parentObservationId"] == root["id"] for row in children), trace_id
    (tool,) = [row for row in children if row["name"] == "exec_command" and row["type"] == "TOOL"]
    generations = sorted(
        (row for row in children if row["name"] == "LLM" and row["type"] == "GENERATION"),
        key=lambda row: int(row["metadata"]["codex.step_index"]),
    )
    first, last = generations
    (call,) = unbox_object(first["output"])["tool_calls"]
    assert call["name"] == "exec_command" and call["id"] == record["callId"], trace_id
    assert tool["metadata"]["codex.call_id"] == record["callId"], trace_id
    assert unbox_object(call["arguments"]) == unbox_object(tool["input"]) == record["toolArguments"], trace_id
    assert fixture_stdout(tool["output"]) == record["toolOutput"], (trace_id, "Langfuse tool output")
    assert unbox_object(last["output"]) == {"content": record["reply"]}, (trace_id, "Langfuse final reply")
    tool_messages = [
        message for message in unbox_object(last["input"])
        if message["role"] == "tool" and message.get("tool_call_id") == record["callId"]
    ]
    assert any(fixture_stdout(message["content"]) == record["toolOutput"] for message in tool_messages), (
        trace_id, "Langfuse final generation input"
    )
    usage = []
    for generation in generations:
        tokens = {key: generation["usageDetails"][key] for key in ("input", "output", "total")}
        assert tokens == {"input": 12, "output": 4, "total": 16}, (trace_id, tokens)
        usage.append({"observationId": generation["id"], "usage": tokens})
    return tool["id"], usage


def mock_turns(turns, previous):
    conversation = credential("otel-project")
    diagnostic = credential("otel-diagnostics")
    output = {}
    for role, turn in turns.items():
        query = urlencode(
            {
                "sessionId": turn["thread"],
                "fields": "core,basic,io,metadata,trace_context,usage",
            }
        )
        for _ in range(18):
            chat = read(conversation, "/api/public/v2/observations?" + query)
            native = read(diagnostic, "/api/public/v2/observations?" + query)
            roots = [row for row in chat if row["name"] == "Codex Turn"]
            matched = [
                root
                for record in turn["turns"]
                for root in roots
                if record["prompt"] == root.get("input")
                and record["reply"] == root.get("output")
            ]
            generations = [row for row in chat if row["name"] == "LLM"]
            tools = [row for row in chat if row["type"] == "TOOL"]
            if (
                native
                and len(roots) == len(matched) == len(tools) == len(turn["turns"])
                and len(generations) == 2 * len(turn["turns"])
            ):
                break
            time.sleep(2)
        else:
            raise AssertionError(
                f"{role} thread {turn['thread']} in Langfuse: "
                f"{len(roots)} turn roots, {len(matched)} exact matches, "
                f"{len(generations)} LLM generations, {len(tools)} tools, "
                f"{len(native)} native observations"
            )
        trace_ids = [root["traceId"] for root in matched]
        assert len(set(trace_ids)) == len(roots) == 2
        evidence = []
        for record, root in zip(turn["turns"], matched, strict=True):
            metadata = root["metadata"]
            assert root["isRootObservation"]
            assert metadata["codex.host"] == role
            assert metadata["codex.thread_id"] == turn["thread"]
            assert metadata["codex.model_provider"] == "stean_fixture"
            assert metadata["codex.tool_call_count"] == 1
            tool_id, usage = fixture_observations(record, root, chat)
            start, end = (
                datetime.fromisoformat(root[field]) for field in ("startTime", "endTime")
            )
            for request in record["mockRequests"]:
                request_time_ms = request["timestampUnixUs"] // 1000
                assert round(start.timestamp() * 1000) <= request_time_ms <= round(end.timestamp() * 1000), (
                    role, root["traceId"], start, request, end
                )
            assert not observations(diagnostic, root["traceId"])
            evidence.append(
                {
                    "turnId": metadata["codex.turn_id"],
                    "cliVersion": metadata["codex.cli_version"],
                    "prompt": record["prompt"],
                    "reply": record["reply"],
                    "fixture": record["fixture"],
                    "mockRequests": record["mockRequests"],
                    "projectId": root["projectId"],
                    "traceId": root["traceId"],
                    "turnObservationId": root["id"],
                    "toolCall": {
                        "id": record["callId"],
                        "observationId": tool_id,
                        "name": "exec_command",
                        "arguments": record["toolArguments"],
                        "output": record["toolOutput"],
                    },
                    "generations": usage,
                }
            )
        assert len({record["turnId"] for record in evidence}) == 2
        assert all(row["sessionId"] == turn["thread"] for row in [*chat, *native])
        assert all(row["name"] == "codex.operation" for row in native)
        diagnostic_rows = json.dumps(native, ensure_ascii=False)
        for recorded in turn["turns"]:
            for key in ("prompt", "reply", "toolOutput"):
                assert json.dumps(recorded[key], ensure_ascii=False)[1:-1] not in diagnostic_rows
        output[role] = {
            "threadId": turn["thread"],
            "officialConversationTraceIds": trace_ids,
            "nativeDiagnosticTraceIds": sorted({row["traceId"] for row in native}),
            "reply": turn["reply"],
            "cliTurns": len(turn["turns"]),
            "turns": evidence,
        }

    for attempt in range(15):
        current = mock_usage()
        for role, turn in turns.items():
            name = "Stean " + role
            old = previous.get(name, {})
            totals = current.get(name, {})
            increase = {
                key: totals.get(key, 0) - old.get(key, 0) for key in ("input", "output")
            }
            if any(increase[key] < turn["usage"][key + "_tokens"] for key in increase):
                break
            output[role]["submittedModelTokenIncrease"] = increase
        else:
            return output
        time.sleep(2)
    raise AssertionError(
        "Tokscale did not persist the mock model usage for both devices"
    )


if __name__ == "__main__":
    if sys.argv[1] == "--mock-usage":
        print(json.dumps(mock_usage()))
    elif sys.argv[1] == "--mock-turns":
        print(json.dumps(mock_turns(*json.loads(sys.argv[2]))))
    else:
        print(json.dumps(verify(json.loads(sys.argv[1]))))
