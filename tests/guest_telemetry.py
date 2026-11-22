"""Qualify project isolation using records persisted by the real Langfuse API."""

import base64
from datetime import datetime
import json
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
            if (
                native
                and len(roots) == len(matched) == len(generations) == len(turn["turns"])
            ):
                break
            time.sleep(2)
        else:
            raise AssertionError(
                f"{role} thread {turn['thread']} in Langfuse: "
                f"{len(roots)} turn roots, {len(matched)} exact matches, "
                f"{len(generations)} LLM generations, {len(native)} native observations"
            )
        trace_ids = [root["traceId"] for root in matched]
        assert len(set(trace_ids)) == len(roots) == 2
        evidence = []
        for record, root, request in zip(
            turn["turns"], matched, turn["mockRequests"], strict=True
        ):
            (generation,) = [
                row for row in generations if row["traceId"] == root["traceId"]
            ]
            metadata = root["metadata"]
            assert root["isRootObservation"] and generation["type"] == "GENERATION"
            assert generation["parentObservationId"] == root["id"]
            assert json.loads(generation["output"]) == {"content": record["reply"]}
            assert metadata["codex.host"] == role
            assert metadata["codex.thread_id"] == turn["thread"]
            assert metadata["codex.model_provider"] == "stean_fixture"
            assert metadata["codex.tool_call_count"] == 0
            tokens = generation["usageDetails"]
            assert (tokens["input"], tokens["output"], tokens["total"]) == (12, 4, 16)
            start, end = (
                datetime.fromisoformat(root[field]) for field in ("startTime", "endTime")
            )
            request_time_ms = request["timestampUnixUs"] // 1000
            assert (
                round(start.timestamp() * 1000)
                <= request_time_ms
                <= round(end.timestamp() * 1000)
            ), (
                role,
                root["traceId"],
                start,
                request,
                end,
            )
            assert not observations(diagnostic, root["traceId"])
            evidence.append(
                {
                    "turnId": metadata["codex.turn_id"],
                    "cliVersion": metadata["codex.cli_version"],
                    "prompt": record["prompt"],
                    "reply": record["reply"],
                    "mockRequest": request,
                    "projectId": root["projectId"],
                    "traceId": root["traceId"],
                    "turnObservationId": root["id"],
                    "generationObservationId": generation["id"],
                    "generationUsage": {
                        key: tokens[key] for key in ("input", "output", "total")
                    },
                }
            )
        assert len({record["turnId"] for record in evidence}) == 2
        assert all(row["sessionId"] == turn["thread"] for row in [*chat, *native])
        assert all(row["name"] == "codex.operation" for row in native)
        diagnostic_rows = json.dumps(native)
        for recorded in turn["turns"]:
            assert recorded["prompt"] not in diagnostic_rows
            assert recorded["reply"] not in diagnostic_rows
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
