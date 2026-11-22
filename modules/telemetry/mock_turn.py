#!/usr/bin/env python3
"""Run two real Codex turns through the local model and Langfuse plugin."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
from urllib.request import urlopen
import uuid

from mock_llm import ADDRESS, MODEL, REPLIES

COLLECTOR = "http://127.0.0.1:17445/v1/traces"
PLUGIN = "tracing@codex-observability-plugin"
HOOK = PLUGIN + ":hooks/hooks.json:stop:0:0"
HOOK_HASH = "sha256:69a05cbfa6984ec5f1433343b45480d5239c119e7332ae863f9865edc2efec74"
CONTENT_HASH = "sha256:f8112f4fac96878e77429ad0bda9b766822d00717df91f99dcbf6c589d0c15fd"
TURN_TIMEOUT_SECONDS = 120


def invoke(base, work, env, scenario, thread=None):
    prompt = f"Stean workspace acceptance [{scenario}]. [stean:{scenario}]"
    prefix, options = base
    command = (
        [*prefix, "resume", *options, thread, prompt]
        if thread
        else [*prefix, *options, prompt]
    )
    result = subprocess.run(
        command,
        cwd=work,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
        check=True,
        timeout=TURN_TIMEOUT_SECONDS,
        env=env,
    )
    events = [json.loads(line) for line in result.stdout.splitlines()]
    (thread_id,) = [
        event["thread_id"] for event in events if event["type"] == "thread.started"
    ]
    uuid.UUID(thread_id)
    assert thread is None or thread_id == thread
    (reply,) = [
        event["item"]["text"]
        for event in events
        if event["type"] == "item.completed"
        and event["item"]["type"] == "agent_message"
    ]
    (usage,) = [event["usage"] for event in events if event["type"] == "turn.completed"]
    assert reply == REPLIES[scenario]
    return {"thread": thread_id, "prompt": prompt, "reply": reply, "usage": usage}


def run_turns(scenario):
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
        first = invoke(command, work, env, scenario)
        follow_up = "ready" if scenario == "summary" else "summary"
        second = invoke(command, work, env, follow_up, first["thread"])
    for record, expected in ((first, (12, 4)), (second, (24, 8))):
        usage = record["usage"]
        assert (usage["input_tokens"], usage["output_tokens"]) == expected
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
    parser.add_argument("scenario", choices=tuple(REPLIES), default="ready", nargs="?")
    print(json.dumps(run_turns(parser.parse_args().scenario)))
