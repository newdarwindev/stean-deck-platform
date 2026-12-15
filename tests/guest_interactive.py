"""Live test of the real interactive launcher, receipts, Langfuse and rendered footer."""

import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import uuid

sys.path.insert(0, "/opt/stean/modules/monitoring")
from observations_api import Project


def wait(check, description, seconds):
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        if result := check():
            return result
        time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for {description}")


def rollout(pid):
    for f in Path("/proc", pid, "fd").iterdir():
        path = f.resolve()
        if path.name.startswith("rollout-") and path.suffix == ".jsonl":
            uuid.UUID(path.stem[-36:])
            return path
    return None


def main():
    os.umask(0o077)
    home = Path.home()
    os.chdir(home)
    role = socket.gethostname().split(".")[0]
    if role not in ("left", "right") or home != Path("/home/operator"):
        raise SystemExit("Only the isolated Stean operators run this check")
    name = "stean-cost-" + secrets.token_hex(8)

    def tmux(*args):
        return subprocess.check_output(
            ["tmux", "-u", "-L", name, *args], timeout=5, text=True
        ).strip()

    def capture():
        return tmux("capture-pane", "-pt", "probe:")

    def submit(prompt, expected):
        wait(lambda: "› Ask Codex to do anything" in capture(), "a blank prompt", 15)
        start = time.monotonic()
        tmux("send-keys", "-t", "probe:", "-l", "--", prompt)
        time.sleep(0.4)
        tmux("send-keys", "-t", "probe:", "Enter")
        wait(lambda: expected in capture(), f"footer {expected}", 80)
        return round(time.monotonic() - start, 1)

    project = Project()
    project.verify()
    tmux(
        "-f",
        "/dev/null",
        "new-session",
        "-d",
        "-x",
        "122",
        "-y",
        "22",
        "-s",
        "probe",
        "/usr/local/bin/codex",
    )
    try:
        pid = tmux("display-message", "-pt", "probe:", "#{pane_pid}")
        first = submit("hi", "$0.16 / $0.16")
        path = wait(lambda: rollout(pid), "a live CLI thread", 4)
        second = submit(".langfuse tokens", "$0.48 / $0.32")
        assert path == rollout(pid)
        receipt = path.with_name(path.name + ".langfuse")
        assert len(receipt.read_text().splitlines()) == 2
        rows = project.observations(sessionId=path.stem[-36:])
        turns = [r for r in rows if r["name"] == "Codex Turn"]
        assert len(turns) == 2
        assert {r["input"] for r in turns} == {"hi", ".langfuse tokens"}
        assert all(r["output"] and r["metadata"]["codex.host"] == role for r in turns)
        assert len({r["traceId"] for r in turns}) == 2
        (tool,) = [r for r in rows if r["type"] == "TOOL"]
        assert f"STEAN-REPORT tokens {role} " in tool["output"]
        tool_turn = next(r for r in turns if r["input"] == ".langfuse tokens")
        assert tool["parentObservationId"] == tool_turn["id"]
        generations = [r for r in rows if r["type"] == "GENERATION"]
        assert len(generations) == 3
        assert all(
            r["usageDetails"]["total"] == 16 and r["costDetails"]["total"] == 0.16
            for r in generations
        )
        print(
            json.dumps(
                dict(
                    role=role,
                    receipts=2,
                    turns=2,
                    generations=3,
                    tools=1,
                    tokens=48,
                    costUSD=0.48,
                    lastTurnUSD=0.32,
                    footerSeconds=[first, second],
                )
            )
        )
    finally:
        subprocess.run(
            ["tmux", "-L", name, "kill-server"], timeout=5, stderr=subprocess.DEVNULL
        )


if __name__ == "__main__":
    main()
