"""Add one native PulseAudio control, retaining the existing panel order."""

import re
import subprocess

PANEL = "/panels/panel-1/plugin-ids"
MIXER = "/opt/stean/modules/desktop/media/mixer"


def xf(*args):
    return subprocess.check_output(
        ["xfconf-query", "-c", "xfce4-panel", *args], text=True, timeout=6
    )


def layout(state, ids):
    plugins = dict(re.findall(r"^/plugins/plugin-(\d+)\s+(\S+)", state, re.M))
    if not ids or any(key not in plugins for key in ids):
        raise ValueError("The existing Xfce panel is not ready")
    row = list(ids)
    existing = next((key for key in ids if plugins[key] == "pulseaudio"), None)
    if existing:
        return existing, row
    occupied = {int(i) for i in re.findall(r"/plugins/plugin-(\d+)", state)}
    new = str(max(occupied) + 1)
    clock = next((i for i, key in enumerate(ids) if plugins[key] == "clock"), len(ids))
    row.insert(clock, new)
    return new, row


def main():
    raw = xf("-l", "-v")
    buttons = [line for line in xf("-p", PANEL).splitlines() if line.isdecimal()]
    ident, order = layout(raw, buttons)
    base = f"/plugins/plugin-{ident}"

    def setting(key, kind, value):
        xf("-p", base + key, "-n", "-t", kind, "-s", value)

    if order != buttons:
        setting("", "string", "pulseaudio")
        setting("/enable-keyboard-shortcuts", "bool", "true")
        setting("/show-notifications", "bool", "true")
    setting("/mixer-command", "string", MIXER)
    # Time-only mode. Never label local time as UTC on a non-UTC machine.
    for clock in re.findall(r"^/plugins/plugin-(\d+)\s+clock\s*$", raw, re.M):
        if clock in order:
            base = f"/plugins/plugin-{clock}"
            setting("/digital-layout", "uint", "3")
            setting("/digital-time-format", "string", "%H:%M %Z")
            setting("/digital-time-font", "string", "Cantarell Bold 10")
    if order != buttons:
        xf(
            "-p",
            PANEL,
            "-n",
            "-a",
            *(a for key in order for a in ("-t", "int", "-s", key)),
        )
        subprocess.run(["xfce4-panel", "-r"], timeout=10, check=False)


if __name__ == "__main__":
    main()
