"""A loopback Responses API fixture with deterministic, tool-free replies."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import uuid
from urllib.parse import urlsplit

ADDRESS = ("127.0.0.1", 17601)
MODEL = "gpt-5.5"
REPLIES = {
    "ready": "STEAN_FIXTURE_READY",
    "summary": "The isolated Stean fixture is ready.",
}
USAGE = {
    "input_tokens": 12,
    "input_tokens_details": {"cached_tokens": 0},
    "output_tokens": 4,
    "output_tokens_details": {"reasoning_tokens": 0},
    "total_tokens": 16,
}


def user_text(items):
    if isinstance(items, str):
        return items
    for item in reversed(items or []):
        if isinstance(item, dict) and item.get("role") == "user":
            content = item.get("content", [])
            if isinstance(content, str):
                return content
            return " ".join(
                part["text"]
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
    return ""


def response(prompt):
    scenario = "summary" if "[stean:summary]" in prompt else "ready"
    part = {"type": "output_text", "text": REPLIES[scenario], "annotations": []}
    message = {
        "id": "msg_" + uuid.uuid4().hex,
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [part],
    }
    completed = {
        "id": "resp_" + uuid.uuid4().hex,
        "object": "response",
        "model": MODEL,
        "status": "completed",
        "output": [message],
        "usage": USAGE,
    }
    at = {"item_id": message["id"], "output_index": 0, "content_index": 0}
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
        (
            "response.output_item.added",
            {
                "output_index": 0,
                "item": {**message, "status": "in_progress", "content": []},
            },
        ),
        ("response.content_part.added", {**at, "part": {**part, "text": ""}}),
        ("response.output_text.delta", {**at, "delta": part["text"]}),
        ("response.output_text.done", {**at, "text": part["text"]}),
        ("response.content_part.done", {**at, "part": part}),
        ("response.output_item.done", {"output_index": 0, "item": message}),
        ("response.completed", {"response": completed}),
    ]
    return completed, events


class Handler(BaseHTTPRequestHandler):
    timeout = 10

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
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object")
            if payload.get("model") != MODEL:
                raise ValueError("Unsupported fixture model")
            prompt = user_text(payload.get("input"))
        except (ValueError, TypeError, UnicodeError):
            self.reply(400, {"error": {"message": "Invalid fixture request"}})
            return
        completed, events = response(prompt)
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
