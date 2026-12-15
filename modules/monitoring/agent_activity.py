"""Project local Codex activity without leaking prompts or command contents."""

from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import subprocess

from terminal_view import watch, GREEN, MUTED, AMBER, PURPLE

ROOT = Path.home() / ".codex/sessions"


def read_row(path):
    fixture = path.name.startswith("rollout-fixture-")
    latest = None
    model = None
    with path.open("rb") as stream:
        length = path.stat().st_size
        if length > 512 * 1024:
            stream.seek(length - 512 * 1024)
            stream.readline()
        for raw in stream:
            try:
                value = json.loads(raw)
                payload = value.get("payload", {})
                if value.get("type") == "turn_context":
                    model = payload.get("model")
                if (
                    value.get("type") == "event_msg"
                    and payload.get("type") == "token_count"
                ):
                    info = payload.get("info") or {}
                    usage = info.get("total_token_usage") or info.get(
                        "last_token_usage"
                    )
                    if usage is not None:
                        stamp = datetime.fromisoformat(
                            value["timestamp"].replace("Z", "+00:00")
                        )
                        latest = {
                            "utc": stamp.astimezone(timezone.utc).strftime(
                                "%m-%d %H:%M"
                            ),
                            "in": int(usage["input_tokens"]),
                            "out": int(usage["output_tokens"]),
                            "source": "Timer" if fixture else "Codex",
                            "model": model or "unavailable",
                            "scope": "turn"
                            if not info.get("total_token_usage")
                            else "session",
                        }
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
    return latest


def collect():
    files = sorted(
        (
            p
            for p in ROOT.glob("*/*/*/rollout-*.jsonl")
            if p.is_file() and not p.is_symlink()
        ),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    entries = []
    for path in files[:24]:
        row = read_row(path)
        if row:
            entries.append(row)
        if len(entries) >= 11:
            break
    source = (
        subprocess.run(
            ["systemctl", "is-active", "--quiet", "stean-mock-llm"], timeout=3
        ).returncode
        == 0
    )
    return entries, source


def draw(screen, data):
    entries, running = data
    state = "Loopback ready" if running else "Loopback down"
    screen.pair(
        "Codex Agents   /   " + socket.gethostname().split(".")[0],
        state,
        GREEN if running else AMBER,
    )
    if screen.height > 5:
        screen.line(
            "UTC               Source       Input    Output     Scope         Model",
            MUTED,
        )
    if not entries:
        screen.line("No local usage samples yet", MUTED)
    for row in entries[: max(1, screen.height - 2)]:
        stamp, source = row["utc"], row["source"]
        # Fixed columns are assembled from known fields, never raw session text.
        screen.line(
            f"{stamp}   {source:<7}    {row['in']:>8,}  {row['out']:>8,}     {row['scope']:<10}    {row['model']}",
            PURPLE if source == "Codex" else MUTED,
        )


if __name__ == "__main__":
    watch(collect, draw, 10)
