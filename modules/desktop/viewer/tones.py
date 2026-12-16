"""Shared colours for the Stean chrome, following the pinned Langfuse Monitor."""

import fcntl
import os
import re
from pathlib import Path
import socket
import sys
import subprocess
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
# A thin line remains just discernible against SURFACE without competing with focus.
BORDER = {key: blend(key, 0.072, "#090f17") for key in ACCENT}
BORDER["viewer"] = "#101f28"
REST = THEME + " Quiet"


def panel_theme(role):
    source = Path(__file__).with_name("panel.css").read_text()
    return MARK + source.replace("@BASE@", SURFACE[role]).replace(
        "@ROLE@", ACCENT[role]
    ).replace("@TINT@", TINT[role])


def frames(home, role, quiet=False):
    """Recolour the packaged Lima frame pieces without changing their dimensions."""
    base = home / ".themes" / "Lima Dark" / "xfwm4"
    if not base.is_dir():
        return
    dest = home / ".themes" / (REST if quiet else THEME) / "xfwm4"
    active = BORDER[role] if quiet else ACCENT[role]
    marker = dest / ".stean"
    if (
        dest.parent.is_symlink()
        or dest.is_symlink()
        or (dest.exists() and not marker.is_file())
    ):
        raise ValueError("Custom window theme already exists")
    pieces = sorted(base.glob("*.xpm"))
    if len(pieces) != 24:
        raise ValueError("Incomplete Lima frame set")
    files = {}
    for part in pieces:
        color = BORDER[role] if part.stem.endswith("-inactive") else active
        data, n = re.subn(r"\. c #[a-fA-F0-9]{6}", ". c " + color, part.read_text())
        if n != 1:
            raise ValueError("Unknown Lima frame")
        files[part.name] = data
    data = (base / "themerc").read_text()
    for key, color in (("active", active), ("inactive", BORDER[role])):
        data = re.sub(rf"(?m)^{key}_text_color=.*$", f"{key}_text_color={color}", data)
    files["themerc"] = data
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not marker.exists():
        marker.touch(mode=0o600, exist_ok=False)
    for name, data in files.items():
        target = dest / name
        if target.is_symlink():
            raise ValueError("Unsafe window theme entry")
        if target.exists() and target.read_text() == data:
            continue
        with tempfile.NamedTemporaryFile("w", dir=dest, delete=False) as f:
            f.write(data)
        os.replace(f.name, target)


def install(home, role):
    if (home / ".themes" / THEME).is_symlink():
        raise ValueError("Custom theme link already exists")
    theme = home / ".themes" / THEME / "gtk-3.0"
    theme.mkdir(mode=0o700, parents=True, exist_ok=True)
    if theme.is_symlink():
        raise ValueError("Custom GTK theme link already exists")
    data = panel_theme(role)
    for name in ("gtk.css", "gtk-dark.css"):
        target = theme / name
        if target.is_symlink() or (
            target.exists() and not target.read_text().startswith(MARK)
        ):
            raise ValueError("Custom theme already exists")
    frames(home, role)
    if role in ("left", "right"):
        frames(home, role, True)
    for name in ("gtk.css", "gtk-dark.css"):
        target = theme / name
        if target.exists() and data == target.read_text():
            continue
        with tempfile.NamedTemporaryFile("w", dir=theme, delete=False) as f:
            f.write(data)
        os.replace(f.name, target)


def set_focus(selected):
    """Update only the managed Xfwm frame on the active xrdp session bus."""
    path = Path(f"/run/user/{os.getuid()}/stean-ui.env")
    address = next(
        (
            line.partition("=")[2]
            for line in path.read_text().splitlines()
            if line.startswith("DBUS_SESSION_BUS_ADDRESS=")
        ),
        "",
    )
    if not address.startswith("unix:"):
        raise ValueError("Waiting for the Xfce session")
    theme = THEME if selected else REST
    if not (Path.home() / ".themes" / theme / "xfwm4/.stean").is_file():
        raise ValueError("Missing Stean frame")
    env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address)
    args = ["xfconf-query", "-c", "xfwm4", "-p", "/general/theme"]
    active = subprocess.check_output(args, env=env, timeout=2, text=True).strip()
    if active in (THEME, REST) and active != theme:
        subprocess.run(args + ["-s", theme], env=env, check=True, timeout=2)


if __name__ == "__main__":
    name = socket.gethostname().split(".")[0]
    if sys.argv[1:] == ["panel"]:
        install(Path.home(), name)
        print(THEME)
    elif name in ("left", "right") and sys.argv[1:] in (["selected"], ["quiet"]):
        with Path(f"/run/user/{os.getuid()}/stean-frame.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            set_focus(sys.argv[1] == "selected")
    elif sys.argv[1:] == ["tmux"]:
        print(ACCENT[name], TINT[name], BORDER[name])
    else:
        raise SystemExit("Expected panel, tmux, selected or quiet")
