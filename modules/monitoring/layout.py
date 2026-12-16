"""Tile managed X11 frames in their guest workarea without activating a window."""

import re
import runpy
from pathlib import Path
import socket
import subprocess
import time
import sys


def positions(role, w, h):
    if role == "right":
        lower = (h - min(h // 12, 68) - 24) * 35 // 100
        upper = h - lower - 24
        frames = {
            "STRIX OBSERVE": (0, 12, 0, w - 24, upper),
            "Codex Agents": (0, 12, upper + 12, w - 24, lower),
        }
        panels = ["Resources", "Repositories and Actions", "Engineering KPIs"]
        if w >= 1850 and h >= 840:
            frames.update(
                zip(
                    panels,
                    [
                        (1, w - 490, 0, 490, h - 278),
                        (1, 0, 0, w - 490, h - 278),
                        (1, 0, h - 278, w, 278),
                    ],
                )
            )
        else:
            frames.update({name: (i, 0, 0, w, h) for i, name in enumerate(panels, 1)})
        return frames
    frames = target_frames("left", (0, 0, w, h))
    _, y, width, height = frames["Langfuse Monitor"]
    frames.update(
        {
            "Deck controls": (width + 16, y, max(1, w - width - 24), height),
        }
    )
    return {
        **{name: (0, *rect) for name, rect in frames.items()},
        "Console resources": (3, 0, 0, w, h),
        "Isolated kiosk": (1, 0, 0, w, h),
    }


def output(*args):
    return subprocess.check_output(
        args, text=True, stderr=subprocess.DEVNULL, timeout=4
    )


def workarea():
    for line in output("wmctrl", "-d").splitlines():
        if line.split()[1] == "*":
            return tuple(
                map(int, re.search(r"WA: (\d+),(\d+) (\d+)x(\d+)", line).groups())
            )
    raise ValueError("No active guest workspace")


def place(wid, origin, frame):
    workspace, x, y, w, h = frame
    props = output(
        "xprop",
        "-id",
        wid,
        "_NET_FRAME_EXTENTS",
        "_NET_WM_DESKTOP",
        "WM_NORMAL_HINTS",
        "_NET_WM_STATE",
    )
    match = re.search(r"EXTENTS\(CARDINAL\) = (\d+), (\d+), (\d+), (\d+)", props)
    if "_NET_WM_STATE_FULLSCREEN" in props:
        # F11 is a deliberate operator request, including small native TUIs.
        return True
    if "_NET_WM_STATE_SHADED" in props:
        # A managed dashboard pane cannot be tiled while Xfwm has rolled it
        # into its title bar. Restore it and let the next pass place it.
        subprocess.run(
            ["wmctrl", "-ir", wid, "-b", "remove,shaded"], check=True
        )
        return False
    if "_NET_WM_STATE_MAXIMIZED_" in props:
        subprocess.run(
            ["wmctrl", "-ir", wid, "-b", "remove,maximized_vert,maximized_horz"],
            check=True,
        )
        return False
    if not match:
        return False
    l, r, t, b = map(int, match.groups())
    if "resize increment" in props:
        subprocess.run(["xprop", "-id", wid, "-remove", "WM_NORMAL_HINTS"], check=True)
    if f"_NET_WM_DESKTOP(CARDINAL) = {workspace}\n" not in props:
        subprocess.run(["wmctrl", "-ir", wid, "-t", str(workspace)], check=True)
    geom = (x + origin[0], y + origin[1], max(1, w - l - r), max(1, h - t - b))
    subprocess.run(
        ["wmctrl", "-ir", wid, "-e", "0," + ",".join(map(str, geom))], check=True
    )
    return True


def command(*args):
    return subprocess.check_output(
        args, text=True, stderr=subprocess.DEVNULL, timeout=3
    )


def target_frames(role, area):
    x, y, width, height = area
    if role == "right":
        reserve = min(height // 12, 68)
        lower = (height - reserve - 24) * 35 // 100
        upper = height - lower - 24
        return {
            "STRIX OBSERVE": (x + 12, y, width - 24, upper),
            "Codex Agents": (x + 12, y + upper + 12, width - 24, lower),
        }
    lower = min(224, (height * 22 + 50) // 100)
    agent_y = height - lower - 24
    return {
        "Langfuse Monitor": (
            x + 8,
            y + 8,
            min(width - 16, width * 76 // 100),
            agent_y - 16,
        ),
        "Codex Agents": (x + 24, y + agent_y, width - 48, lower),
    }


def display_area():
    geometry = command("xrandr", "--listmonitors").splitlines()[1:]
    monitor = next((row for row in geometry if "+*" in row), geometry[0])
    width, height, x, y = map(
        int, re.search(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)", monitor).groups()
    )
    return x, y, width, height


def windows():
    return {
        title: ident
        for line in command("wmctrl", "-l").splitlines()
        for parts in [line.split(maxsplit=3)]
        if len(parts) == 4
        for ident, _, _, title in [parts]
    }


def extents(window):
    value = command("xprop", "-id", window, "_NET_FRAME_EXTENTS")
    match = re.search(r"=\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", value)
    return tuple(map(int, match.groups())) if match else None


def fit(window, outer, terminal=False):
    decoration = extents(window)
    if decoration is None:
        return False
    left, right, top, bottom = decoration
    x, y, width, height = outer
    if width <= left + right or height <= top + bottom:
        return False
    if terminal:
        hints = command("xprop", "-id", window, "WM_NORMAL_HINTS")
        if "resize increment" in hints:
            command("xprop", "-id", window, "-remove", "WM_NORMAL_HINTS")
            time.sleep(0.12)
    command(
        "wmctrl",
        "-ir",
        window,
        "-e",
        f"1,{x},{y},{width - left - right},{height - top - bottom}",
    )
    return True


def actual_frame(window):
    decoration = extents(window)
    if decoration is None:
        return None
    left, right, top, bottom = decoration
    info = command("xwininfo", "-id", window)
    x, y, width, height = (
        int(re.search(r"^\s*" + field + r":\s+(-?\d+)", info, re.M)[1])
        for field in (
            "Absolute upper-left X",
            "Absolute upper-left Y",
            "Width",
            "Height",
        )
    )
    return x - left, y - top, width + left + right, height + top + bottom


def monitor(role):
    placed = {}
    while True:
        try:
            frames = target_frames(role, display_area())
            ids = windows()
            for title, frame in frames.items():
                window = ids.get(title)
                if window and placed.get(title) != (window, frame):
                    if fit(window, frame, terminal=title != "Langfuse Monitor"):
                        time.sleep(0.12)
                        if actual_frame(window) == frame:
                            placed[title] = window, frame
        except (
            OSError,
            ValueError,
            AttributeError,
            IndexError,
            subprocess.SubprocessError,
        ):
            pass
        time.sleep(0.7)


def fixture_rect(mode, width, height):
    """Bound a launch to the new screen without resizing other desktop apps."""
    tile = re.fullmatch(r"tile-([01])-([12])", mode)
    if tile:
        index, total = map(int, tile.groups())
        if index >= total:
            return None
        x = width * index // total
        return (x + 4, 4, width * (index + 1) // total - x - 8, height - 8)
    native = re.fullmatch(r"native-(\d{1,5})-(\d{1,5})", mode)
    if not native:
        return None
    w, h = map(int, native.groups())
    if min(w, h) < 16:
        return None
    w, h = min(w, width), min(h, height)
    return ((width - w) // 2, (height - h) // 2, w, h)


def refit_fixtures(entries, area):
    x, y, w, h = area
    for line in entries:
        parts = line.split(None, 7)
        if len(parts) < 7 or not parts[1].isdigit():
            continue
        wid, desk = parts[:2]
        try:
            props = output("xprop", "-id", wid, "_STEAN_FIT", "_STEAN_LAUNCH")
            fit = re.search(r'_STEAN_FIT\(UTF8_STRING\) = "([^"]+)"', props)
            mode = fit[1] if fit else ""
            # Existing games stay alive across installation updates.
            if not mode and re.search(
                r'_STEAN_LAUNCH\(UTF8_STRING\) = "(js-[a-z0-9-]+|elisp-[a-z0-9-]+|img)"',
                props,
            ):
                mode = "tile-0-1"
            if not mode and re.search(
                r'_STEAN_LAUNCH\(UTF8_STRING\) = "(game|ss)-[a-z0-9-]+"', props
            ):
                box = actual_frame(wid)
                if box:
                    mode = f"native-{box[2]}-{box[3]}"
                    output(
                        "xprop",
                        "-id",
                        wid,
                        "-f",
                        "_STEAN_FIT",
                        "8u",
                        "-set",
                        "_STEAN_FIT",
                        mode,
                    )
            wanted = fixture_rect(mode, w, h)
            if wanted:
                place(wid, (x, y), (int(desk), *wanted))
        except (OSError, ValueError, subprocess.SubprocessError):
            continue


def restore_foreground(managed):
    """Xfwm may stack newly tiled terminals above the still focused window."""
    value = output("xprop", "-root", "_NET_ACTIVE_WINDOW", "_NET_CLIENT_LIST_STACKING")
    active, _, order = value.partition("\n")
    focused = re.search(r"0x[\da-f]+", active)
    if not focused:
        return
    wid = int(focused[0], 16)
    ids = [int(item, 16) for item in re.findall(r"0x[\da-f]+", order)]
    frames = {int(item, 16) for item in managed}
    if (
        wid not in frames
        and wid in ids
        and any(item in frames for item in ids[ids.index(wid) + 1 :])
    ):
        # Raise only. Never activate another application, change focus or
        # switch workspaces when a background window is recreated.
        output("xdotool", "windowraise", hex(wid))


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop/viewer"))
    from edge_panels import PanelGuard

    panels = PanelGuard()
    source = (
        Path(__file__).resolve().parents[2]
        / "packaged/strix-observe/.local/bin/monitoring-terminal-layout"
    )
    tiles = runpy.run_path(str(source))["rdp_tiles"] if source.is_file() else None
    last = {}
    last_area = None
    while True:
        try:
            x, y, w, h = workarea()
            area = (x, y, w, h)
            changed = last_area != area
            if changed:
                frames = positions(socket.gethostname().split(".")[0], w, h)
                if tiles:
                    # The reference reads the primary rdp* output and its real offsets.
                    reference = tiles()
                    if reference:
                        for key, title in [
                            ("strix", "STRIX OBSERVE"),
                            ("agents", "Codex Agents"),
                        ]:
                            ox, oy, ww, hh = reference[key]
                            frames[title] = (0, ox - x, oy - y, ww, hh)
                last_area = area
            seen = {}
            tiled = set()
            entries = output("wmctrl", "-lG").splitlines()
            panels.check(entries, h, w)
            if changed:
                refit_fixtures(entries, area)
            for line in entries:
                parts = line.split(None, 7)
                if len(parts) < 8 or parts[7] not in frames:
                    continue
                wid, title = parts[0], parts[7]
                frame = frames[title]
                sig = (x, y, frame, tuple(parts[1:6]))
                if last.get(wid) == sig:
                    seen[wid] = sig
                elif place(wid, (x, y), frame):
                    seen[wid] = sig
                    if parts[1] == "0":
                        tiled.add(wid)
            if tiled:
                restore_foreground(tiled)
            last = seen
        except (OSError, ValueError, subprocess.SubprocessError):
            last = {}
        time.sleep(1)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        monitor(sys.argv[1])
    else:
        main()
