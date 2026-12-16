"""Shared colours for the Stean chrome, following the pinned Langfuse Monitor."""

import os
from pathlib import Path
import socket
import sys
import tempfile

# host_colors.rgb_hex(host_colors.host_rgb("guest/" + role)) from langfuse-monitor.
ACCENT = {"left": "#e681cb", "right": "#81e6dd", "viewer": "#53c6ff"}
# Tint the base lightly and the secondary surfaces a little more. Warnings, errors and focus keep their meaning.
CANVAS = "#111a24"
TEXT = "#e5edf5"
MUTED = "#a6b8ca"
FOCUS = "#53c6ff"
LIVE = "#86dfc9"
THEME = "Stean Monitor"
MARK = "/* Managed by Stean Monitor */\n"


def blend(role, opacity, base=CANVAS):
    """Mix the monitor's host hue into a deep surface, without tinting its text."""
    if role not in ("left", "right"):
        return base
    channels = zip(bytes.fromhex(base[1:]), bytes.fromhex(ACCENT[role][1:]))
    return "#" + "".join(f"{round(x + (y - x) * opacity):02x}" for x, y in channels)


SURFACE = {key: blend(key, 0.055) for key in ACCENT}
TINT = {key: blend(key, 0.13) for key in ACCENT}
TINT["viewer"] = "#1c2c3a"


def panel_theme(role):
    source = Path(__file__).with_name("panel.css").read_text()
    return MARK + source.replace("@BASE@", SURFACE[role]).replace(
        "@ROLE@", ACCENT[role]
    ).replace("@TINT@", TINT[role])


def install(home, role):
    theme = home / ".themes" / THEME / "gtk-3.0"
    theme.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = panel_theme(role)
    for name in ("gtk.css", "gtk-dark.css"):
        target = theme / name
        if target.is_symlink() or (
            target.exists() and not target.read_text().startswith(MARK)
        ):
            raise ValueError("Custom theme already exists")
    for name in ("gtk.css", "gtk-dark.css"):
        target = theme / name
        if target.exists() and data == target.read_text():
            continue
        with tempfile.NamedTemporaryFile("w", dir=theme, delete=False) as f:
            f.write(data)
        os.replace(f.name, target)


if __name__ == "__main__":
    name = socket.gethostname().split(".")[0]
    if sys.argv[1:] == ["panel"]:
        install(Path.home(), name)
        print(THEME)
    elif sys.argv[1:] == ["tmux"]:
        print(ACCENT[name], TINT[name])
    else:
        raise SystemExit("Expected panel or tmux")
