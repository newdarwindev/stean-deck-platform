"""Replay a tool call and its follow-up through the loopback Responses API."""

import json
import re
import shlex
import socket
import sys
import uuid
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import mock_dash
import mock_display
import mock_fleet
import mock_langfuse
import mock_speech
from mock_prompts import direct_reply

ADDRESS = ("127.0.0.1", 17601)
MODEL = "gpt-5.5"
FIXTURE_PATH = Path(__file__).with_name("mock_fixtures.jsonl")
with FIXTURE_PATH.open(encoding="utf-8") as corpus:
    FIXTURES = {record["id"]: record for record in map(json.loads, corpus)}
TOOL = "exec_command"
MARKER = re.compile(r"\[stean:([a-z0-9-]+)\]")
USAGE = {
    "input_tokens": 12,
    "input_tokens_details": {"cached_tokens": 0},
    "output_tokens": 4,
    "output_tokens_details": {"reasoning_tokens": 0},
    "total_tokens": 16,
}


def content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(part["text"] for part in content if "text" in part)
    return ""


def tool_arguments(fixture_id):
    family, _, name = fixture_id.partition("-")
    live = {"dash": mock_dash.ACTIONS, "langfuse": mock_langfuse.REPORTS}
    if family in ("mail", "shutdown"):
        if not mock_fleet.valid(fixture_id):
            raise ValueError("Unknown guest command")
        script = Path(__file__).with_name("mock_fleet.py").resolve()
    elif family in mock_display.FAMILIES and fixture_id not in FIXTURES:
        mock_display.parse(fixture_id)
        script = Path(__file__).with_name("mock_display.py").resolve()
    elif family in live and name in live[family]:
        script = Path(__file__).with_name(f"mock_{family}.py").resolve()
        fixture_id = name
    else:
        script = Path(__file__).with_name("mock_tool.py").resolve()
    return {
        "cmd": shlex.join((sys.executable, str(script), fixture_id)),
        "yield_time_ms": {"mail": 55000, "shutdown": 35000}.get(family, 10000),
        "max_output_tokens": 3000,
    }


def tool_output(text):
    # exec_command prefixes its stdout with exit status and timing information.
    return re.split(r"(?:^|\n)(?:Final output|Output):\n", text, maxsplit=1)[-1].rstrip(
        "\n"
    )


def live_turn(direct, result, ordinal):
    role = socket.gethostname().partition(".")[0]
    if "fleet" in direct:
        name = direct["fleet"]
        label = "Guest mail and power controls require RIGHT"
        allowed = role == "right"
    elif "display" in direct:
        name = direct["display"]
        label = mock_display.title(name)
        allowed = role in ("left", "right")
    elif "dash" in direct:
        name = direct["dash"]
        label = mock_dash.ACTIONS[name]
        allowed = mock_dash.enabled(name, role)
    else:
        name = direct["langfuse"]
        label = mock_langfuse.REPORTS[name]
        allowed = role in ("left", "right") and (
            role == "left" or name not in mock_langfuse.PROJECTS
        )
    tag = sha256(f"{direct['id']}:{ordinal}".encode()).hexdigest()[:24]
    call_id = "call_" + tag
    if not allowed:
        return (
            {
                **direct,
                "reply": f"{label}. Select the matching guest in the Workbench.",
            },
            call_id,
            "direct",
        )
    if result is None:
        return direct, call_id, "tool"
    if result.get("call_id") != call_id:
        raise ValueError("View call ID does not match")
    output = tool_output(content_text(result.get("output")))
    if "fleet" in direct:
        return {**direct, "reply": mock_fleet.result(name, output)}, call_id, "reply"
    if "display" in direct:
        return (
            {**direct, "reply": mock_display.message(name, role, output)},
            call_id,
            "reply",
        )
    if "langfuse" in direct:
        return (
            {**direct, "reply": mock_langfuse.result(name, role, output)},
            call_id,
            "reply",
        )
    receipt = re.fullmatch(
        rf"STEAN-VIEW {name} {role} ([1-4]) (\d{{2,5}}x\d{{2,5}})", output.strip()
    )
    if receipt:
        message = (
            f"**{role.upper()}** · Workspace {receipt[1]} · {receipt[2]}  \n{label}"
        )
    else:
        message = f"Could not confirm the {role} desktop. Check the RDP session and try `.dash status`."
    return {**direct, "reply": message}, call_id, "reply"


def turn_request(items):
    # A resumed thread also sends the previous turn's calls and results.
    if isinstance(items, str):
        items = [{"role": "user", "content": items}]
    prompts = []
    result = None
    for item in items or []:
        if item.get("role") == "user":
            prompts.append(content_text(item.get("content")))
            result = None
        elif item.get("type") == "function_call_output":
            result = item

    prompt = prompts[-1] if prompts else ""
    direct = direct_reply(prompts, FIXTURES)
    if direct and "card" in direct:
        prompt = "[stean:" + direct["card"] + "]"
    elif direct and any(k in direct for k in ("dash", "langfuse", "display", "fleet")):
        return live_turn(direct, result, len(prompts))
    elif direct:
        if result is not None:
            raise ValueError("This fixture does not request tool output")
        tag = sha256(direct["id"].encode()).hexdigest()[:24]
        return direct, "call_" + tag, "direct"

    marker = MARKER.search(prompt)
    if not marker or marker[1] not in FIXTURES:
        raise ValueError("Unknown local fixture. Try hi or .. to list the fixtures.")
    fixture = FIXTURES[marker[1]]
    call_id = "call_" + sha256(prompt.encode()).hexdigest()[:24]
    if result is not None and (
        result.get("call_id") != call_id
        or tool_output(content_text(result.get("output"))) != fixture["tool_output"]
    ):
        raise ValueError("Fixture tool output or call ID does not match")
    return fixture, call_id, "reply" if result is not None else "tool"


def response(fixture, call_id, phase):
    if phase == "tool":
        arguments = json.dumps(tool_arguments(fixture["id"]))
        item = {
            "id": "fc_" + uuid.uuid4().hex,
            "type": "function_call",
            "name": TOOL,
            "call_id": call_id,
            "arguments": arguments,
            "status": "completed",
        }
        at = {"item_id": item["id"], "output_index": 0}
        initial = {**item, "status": "in_progress", "arguments": ""}
        changes = [
            ("response.function_call_arguments.delta", {**at, "delta": arguments}),
            ("response.function_call_arguments.done", {**at, "arguments": arguments}),
        ]
    else:
        part = {"type": "output_text", "text": fixture["reply"], "annotations": []}
        item = {
            "id": "msg_" + uuid.uuid4().hex,
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [part],
        }
        at = {"item_id": item["id"], "output_index": 0, "content_index": 0}
        initial = {**item, "status": "in_progress", "content": []}
        changes = [
            ("response.content_part.added", {**at, "part": {**part, "text": ""}}),
            ("response.output_text.delta", {**at, "delta": part["text"]}),
            ("response.output_text.done", {**at, "text": part["text"]}),
            ("response.content_part.done", {**at, "part": part}),
        ]

    completed = {
        "id": "resp_" + uuid.uuid4().hex,
        "object": "response",
        "model": MODEL,
        "status": "completed",
        "output": [item],
        "usage": USAGE,
    }
    events = [
        (
            "response.created",
            {
                "response": {
                    **completed,
                    "status": "in_progress",
                    "output": [],
                    "usage": None,
                }
            },
        ),
        ("response.output_item.added", {"output_index": 0, "item": initial}),
        *changes,
        ("response.output_item.done", {"output_index": 0, "item": item}),
        ("response.completed", {"response": completed}),
    ]
    return completed, events


class Handler(BaseHTTPRequestHandler):
    timeout = 10
    fixture_request = None

    def log_request(self, code="-", size="-"):
        if self.fixture_request is None:
            super().log_request(code, size)
            return
        scenario, phase, call_id = self.fixture_request
        self.log_message(
            '"%s" %s %s fixture=%s phase=%s call=%s',
            self.requestline,
            code,
            size,
            scenario,
            phase,
            call_id,
        )

    def reply(self, status, value, content_type="application/json"):
        data = (
            json.dumps(value).encode() if content_type == "application/json" else value
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            self.reply(200, {"status": "ok", "fixture": True})
        elif urlsplit(self.path).path == "/v1/models":
            self.reply(
                200,
                {
                    "object": "list",
                    "models": [],
                    "data": [
                        {
                            "id": MODEL,
                            "object": "model",
                            "created": 0,
                            "owned_by": "stean-fixture",
                        }
                    ],
                },
            )
        else:
            self.reply(404, {"error": {"message": "Unknown fixture route"}})

    def do_POST(self):
        if self.path != "/v1/responses":
            self.reply(404, {"error": {"message": "Unknown fixture route"}})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2 * 1024 * 1024:
                raise ValueError("Invalid content length")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or payload.get("model") != MODEL:
                raise ValueError("Unsupported fixture model")
            fixture, call_id, phase = turn_request(payload.get("input"))
        except (ValueError, TypeError, AttributeError, KeyError) as error:
            message = (
                str(error) if type(error) is ValueError else "Invalid fixture request"
            )
            self.reply(400, {"error": {"message": message}})
            return
        if "speech" in fixture:
            # The phrase is never placed on a command line or in the receipt.
            fixture = {
                "id": fixture["id"],
                "reply": mock_speech.request(*fixture["speech"]),
            }
        self.fixture_request = (fixture["id"], phase, call_id)
        completed, events = response(fixture, call_id, phase)
        if payload.get("stream") is True:
            stream = "".join(
                f"event: {kind}\ndata: {json.dumps({'type': kind, 'sequence_number': index, **data})}\n\n"
                for index, (kind, data) in enumerate(events)
            )
            self.reply(200, stream.encode(), "text/event-stream")
        else:
            self.reply(200, completed)


if __name__ == "__main__":
    with ThreadingHTTPServer(ADDRESS, Handler) as server:
        server.serve_forever()
