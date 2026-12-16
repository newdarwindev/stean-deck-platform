"""Attach a single resizable VTE window to a packaged Stean application."""

from pathlib import Path
import re
import socket
import sys

from layout import target_frames, workarea

BASE = Path(__file__).resolve().parent
SOURCES = BASE.parents[1] / "packaged"
COMMANDS = {
    "Codex Agents": BASE / "agents-terminal.sh",
    "STRIX OBSERVE": BASE / "right/observe.sh",
    "Local Codex usage": BASE.parent / "telemetry/local-usage.sh",
}
LAUNCHERS = {
    "Codex Agents": "codex-agents/.local/bin/codex-agents-desktop",
    "STRIX OBSERVE": "strix-observe/.local/bin/strix-observe-open",
}


def preferences(name, root=SOURCES):
    if name == "Local Codex usage":
        return "JetBrainsMono Nerd Font Mono", 9, "0b1522", "dce9f7"
    source = (root / LAUNCHERS[name]).read_text()
    colors = re.search(r"-bg '#([0-9A-Fa-f]{6})' -fg '#([0-9A-Fa-f]{6})'", source)
    font = re.search(r"-fn 'xft:([^']+):size=(\d+)'", source)
    if not (colors and font):
        raise ValueError("Unrecognized installed terminal settings for " + name)
    return font[1], int(font[2]), *colors.groups()


def font_points(base, width, height, offset=0):
    # Keep eight rows available to the command center at small heights.
    if height < 148:
        adjust = -1
    elif width < 760:
        adjust = -0.5
    elif width < 1070:
        adjust = 0.5
    elif width < 1500:
        adjust = 2
    else:
        adjust = 3
    return max(7.5, min(20, base + adjust + offset))


def main(name):
    sys.path.insert(0, str(BASE.parent / "desktop/viewer"))
    from terminal import run
    from tones import SURFACE, TEXT

    role = socket.gethostname().split(".")[0]
    family, points, _, _ = preferences(name)
    area = workarea()
    popup = name == "Local Codex usage"
    if popup:
        size = (area[2] * 9 // 10, area[3] * 4 // 5)
    else:
        size = target_frames(role, area)[name][2:]
    run(
        name,
        ["/bin/bash", str(COMMANDS[name])],
        lambda w, h, delta: (family, font_points(points, w, h, delta)),
        size,
        SURFACE[role][1:],
        TEXT[1:],
        focus=popup,
        padding=(2, 6),
        fullscreen=True,
    )


if __name__ == "__main__":
    main(sys.argv[1])
