#!/usr/bin/env python3
"""Run two real Codex turns through the local model and Langfuse plugin."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from urllib.request import urlopen
import uuid

from mock_llm import (
    ADDRESS,
    FIXTURES,
    MODEL,
    USAGE,
    tool_arguments,
    tool_output,
    turn_request,
)

COLLECTOR = "http://127.0.0.1:17445/v1/traces"
PLUGIN = "tracing@codex-observability-plugin"
HOOK = PLUGIN + ":hooks/hooks.json:stop:0:0"
HOOK_HASH = "sha256:69a05cbfa6984ec5f1433343b45480d5239c119e7332ae863f9865edc2efec74"
CONTENT_HASH = "sha256:f8112f4fac96878e77429ad0bda9b766822d00717df91f99dcbf6c589d0c15fd"
TURN_TIMEOUT_SECONDS = 120


def wait_for_ingest(timeout=100):
    """The local model can be ready a minute before Langfuse accepts uploads."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            with urlopen("https://left:8443/api/public/ready", timeout=4) as response:
                data = json.load(response)
                if (
                    response.status == 200
                    and isinstance(data, dict)
                    and data.get("status") == "OK"
                ):
                    return
        except (OSError, ValueError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Langfuse is unavailable, no new Codex turn was started")
        time.sleep(2)


def invoke(base, work, env, scenario, thread=None):
    prompt = f"Read the exhibit card [stean:{scenario}]. Replay {uuid.uuid4().hex}."
    fixture, call_id, _ = turn_request(prompt)
    prefix, options = base
    command = (
        [*prefix, "resume", *options, thread, prompt]
        if thread
        else [*prefix, *options, prompt]
    )
    wait_for_ingest()
    result = subprocess.run(
        command,
        cwd=work,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
        timeout=TURN_TIMEOUT_SECONDS,
        env=env,
    )
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if result.returncode:
        errors = [
            event for event in events if event["type"] in ("error", "turn.failed")
        ]
        raise RuntimeError(
            f"Codex fixture {scenario} failed ({result.returncode}): {errors}"
        )
    (thread_id,) = [
        event["thread_id"] for event in events if event["type"] == "thread.started"
    ]
    uuid.UUID(thread_id)
    assert thread is None or thread_id == thread
    completed = [event["item"] for event in events if event["type"] == "item.completed"]
    (tool,) = [item for item in completed if item["type"] == "command_execution"]
    (reply,) = [item["text"] for item in completed if item["type"] == "agent_message"]
    (usage,) = [event["usage"] for event in events if event["type"] == "turn.completed"]
    assert tool["exit_code"] == 0 and tool["status"] == "completed"
    output = tool_output(tool["aggregated_output"])
    assert output == fixture["tool_output"], (scenario, "Codex CLI tool output")
    assert reply == fixture["reply"], (scenario, "Codex CLI reply")
    return {
        "thread": thread_id,
        "fixture": scenario,
        "callId": call_id,
        "prompt": prompt,
        "reply": reply,
        "toolArguments": tool_arguments(scenario),
        "toolOutput": output,
        "usage": usage,
    }


def run_turns(scenarios):
    host = socket.gethostname().split(".")[0]
    origin = f"http://{ADDRESS[0]}:{ADDRESS[1]}"
    with urlopen(origin + "/healthz", timeout=5) as health:
        assert json.load(health) == {"status": "ok", "fixture": True}
    project = Path.home() / ".codex/langfuse.json"
    assert project.stat().st_mode & 0o077 == 0
    assert json.loads(project.read_text())["base_url"] == "https://left:8443"

    overrides = [
        'model_provider="stean_fixture"',
        "model_providers.stean_fixture={"
        f'name="Stean fixture",base_url="{origin}/v1",wire_api="responses",'
        "request_max_retries=0,stream_max_retries=0}",
        'sandbox_mode="read-only"',
        "check_for_update_on_startup=false",
        "analytics.enabled=false",
        "feedback.enabled=false",
        "features.hooks=true",
        f'hooks.state={{"{HOOK}"={{enabled=true,trusted_hash="{HOOK_HASH}",'
        f'trusted_content_hash="{CONTENT_HASH}"}}}}',
        f'otel.environment="stean-fixture-{host}"',
        "otel.trace_exporter={otlp-http={"
        f'endpoint="{COLLECTOR}",protocol="binary"'
        "}}",
    ]
    options = ["--json", "--ignore-rules", "--skip-git-repo-check", "-m", MODEL]
    for override in overrides:
        options.extend(("-c", override))
    command = ["/usr/local/bin/codex", "--no-daemon", "exec"], options
    env = {
        **{
            key: os.environ[key]
            for key in ("HOME", "USER", "LANG")
            if key in os.environ
        },
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "TRACE_TO_LANGFUSE": "true",
        "LANGFUSE_CODEX_FAIL_ON_ERROR": "true",
        "NODE_EXTRA_CA_CERTS": "/usr/local/share/ca-certificates/stean-ca.crt",
    }
    with tempfile.TemporaryDirectory(prefix="stean-codex-turn-") as work:
        env["LANGFUSE_CODEX_METADATA"] = json.dumps(
            {"codex.host": host, "codex.directory": work}
        )
        first = invoke(command, work, env, scenarios[0])
        second = invoke(command, work, env, scenarios[1], first["thread"])
    for completions, record in ((2, first), (4, second)):
        for key in ("input_tokens", "output_tokens"):
            assert record["usage"][key] == completions * USAGE[key], (
                record["fixture"],
                record["usage"],
            )
    usage = second["usage"]
    return {
        "guest": host,
        "thread": first["thread"],
        "reply": first["reply"],
        "turns": [first, second],
        "usage": usage,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("first", choices=FIXTURES, default="pinball-arcade", nargs="?")
    parser.add_argument(
        "second", choices=FIXTURES, default="penguin-library", nargs="?"
    )
    args = parser.parse_args()
    print(json.dumps(run_turns((args.first, args.second)), ensure_ascii=False))
