"""Translate button-only tmux input with the installed, local Codex skill."""

import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time

ROOT = Path("/opt/stean")
NAME = "codex-fixture-pad"
SCRIPT = "skills/fixture-pad/scripts/pad.py"
BUTTONS = "ABXY↑→↓←Z"
TTL = 9


def plugin():
    import tomllib

    home = Path.home() / ".codex"
    spec = json.loads((ROOT / "platform/ui-sources.json").read_bytes())[NAME]
    config = tomllib.loads((home / "config.toml").read_text())
    if not config["plugins"][NAME + "@" + NAME]["enabled"]:
        raise ValueError("Plugin disabled")
    version = spec["release"]["tag"][1:]
    path = home / "plugins/cache" / NAME / NAME / version / SCRIPT
    if (
        path.is_symlink()
        or hashlib.sha256(path.read_bytes()).hexdigest() != spec["files"][SCRIPT]
    ):
        raise ValueError("Changed plugin")
    module = runpy.run_path(str(path))
    return module["lookup"], module["load"](ROOT / "guide/fixtures.json")


def tmux(*args):
    return subprocess.check_output(
        ["tmux", "-N", "-L", "stean-shell", *args],
        timeout=2,
        text=True,
        stderr=subprocess.DEVNULL,
    ).rstrip("\n")


def composer(pane, expected):
    # Exclude copy mode, prompts for permission, active turns and unfinished input.
    state = tmux(
        "display",
        "-pt",
        pane,
        "#{pane_active} #{pane_in_mode} #{pane_current_command} #{cursor_flag} #{cursor_x} #{cursor_y}",
    )
    row = re.fullmatch(r"1 0 codex 1 (\d+) (\d+)", state)
    if row is None or int(row[1]) != 2 + len(expected):
        return False
    lines = tmux("capture-pane", "-pt", pane).splitlines()
    index = int(row[2])
    return (
        index < len(lines)
        and lines[index].strip() == "› " + (expected or "Ask Codex to do anything")
        and not any(
            "esc to interrupt" in line.lower() for line in lines[max(0, index - 3) :]
        )
    )


def previous(state, now):
    seq, _, stamp = state.partition(":")
    if (
        stamp.isdecimal()
        and 0 <= now - int(stamp) < TTL
        and len(seq) < 8
        and all(key in BUTTONS for key in seq)
    ):
        return seq
    return ""


def press(pane, index):
    if not re.fullmatch(r"%\d+", pane) or index not in range(10):
        raise ValueError("Invalid pane or button")

    def note(message):
        # Literal text only, never interpolate fixture text as a tmux format.
        tmux(
            "display-message",
            "-t",
            pane,
            "-d",
            "2800",
            "Pad  ·  " + message.replace("#", "##"),
        )

    state = tmux("show-options", "-pqv", "-t", pane, "@fixture_buttons")
    tmux("set", "-p", "-u", "-t", pane, "@fixture_buttons")
    if index == len(BUTTONS):
        try:
            _, data = plugin()
        except (OSError, KeyError, ValueError, TypeError):
            return note("Install the current fixture guide and controller plugin")
        key = data.get("controller", {}).get("labels", {}).get("Z", "Z")
        return note(f"Ready   ↑ Work   → Sites   ← Play   ↓ Create   {key} Guide")
    if not composer(pane, ""):
        return note("Select an empty, idle Codex prompt")
    now = int(time.monotonic())
    seq = previous(state, now) + BUTTONS[index]
    try:
        lookup, data = plugin()
        result = lookup(data, seq)
    except (OSError, KeyError, ValueError, TypeError):
        return note("No match. Use reset to start again.")
    if "next" in result:
        tmux("set", "-p", "-t", pane, "@fixture_buttons", seq + ":" + str(now))
        labels = data.get("controller", {}).get("labels", {})

        def label(k):
            return labels.get("Z", "Z") if k == "Z" else k

        choices = "   ".join(f"{label(k)} {v}" for k, v in result["next"].items())
        return note(" ".join(map(label, seq)) + "   /   " + choices)
    prompt = result["prompt"]
    if not composer(pane, ""):
        return
    tmux("send-keys", "-t", pane, "-l", "--", prompt)
    # Never press Return unless the same pane still shows the exact prompt.
    for _ in range(12):
        time.sleep(0.035)
        if composer(pane, prompt):
            tmux("send-keys", "-t", pane, "Enter")
            return


if __name__ == "__main__":
    os.umask(0o077)
    press(sys.argv[1], int(sys.argv[2]))
