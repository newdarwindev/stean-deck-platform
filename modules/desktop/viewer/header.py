"""Cell-budgeted tmux headings. No untrusted title is parsed as a tmux format."""

import re
import unicodedata
import shlex
from pathlib import Path

from tones import ACCENT, BORDER, FOCUS as CYAN, LIVE as GREEN, TEXT, MUTED as DIM, TINT

RED = "#ff8497"
GOLD = "#f7c76b"
LILAC = "#d3b6ff"
BASE = TINT["viewer"]
PACKAGE = Path(__file__).resolve().parents[3] / "packaged/lima-workbench"


def window_style(package=PACKAGE):
    """Read the original tmux options as data. Stean owns the SSH transports."""
    options = {
        "window-size": "smallest",
        "fill-character": " ",
        "pane-border-style": "fg=#314961",
        "pane-active-border-style": "fg=#53c6ff",
        "pane-border-status": "top",
    }
    if package.is_dir():
        for line in (package / "remote-workspace.sh").read_text().splitlines():
            if line.startswith("tmux set-window-option -t remote-ssh:Hosts "):
                args = shlex.split(line)
                if len(args) == 6 and args[4] in options:
                    options[args[4]] = args[5]

    # Lima provides the layout. Follow the same host identity as the header
    # even after swapping panes. The keyboard focus is separate from selection.
    def by_host(palette):
        return (
            "#{?#{==:#{@remote_target},left},"
            + palette["left"]
            + ","
            + palette["right"]
            + "}"
        )

    muted = by_host(BORDER)
    options["pane-border-style"] = "fg=" + muted + ",bg=default"
    options["pane-active-border-style"] = (
        "fg=#{?#{@stean_focused}," + by_host(ACCENT) + "," + muted + "},bg=default"
    )
    return options


def palette(package=PACKAGE):
    colors = {
        "⚙": "#89b4fa",
        "▰": "#94e2d5",
        "🌡": "#89dceb",
        "💾": "#b4befe",
        "🎮": "#cba6f7",
        "🏃": "#f5c2e7",
    }
    frames = "🕛🕒🕕🕘"
    if package.is_dir():
        script = (package / "remote-pane-metrics.sh").read_text()
        for symbol, color in re.findall(r"(\S+)\*\) color='(#[a-f\d]{6})'", script):
            colors[symbol.rstrip("️")] = color
        frames = "".join(re.search(r"frames=\(([^)]+)\)", script)[1].split())
    return colors, frames


COLORS, SPIN = palette()


def width(text):
    return sum(
        0
        if unicodedata.combining(c) or c in "\ufe0f\u200d"
        else 2
        if unicodedata.east_asian_width(c) in "WF"
        else 1
        for c in text
    )


def clip(text, cells):
    if cells < 1:
        return ""
    if width(text) <= cells:
        return text
    out = ""
    for char in text:
        if width(out + char) >= cells:
            break
        out += char
    return out + "…"


def application(text, role):
    title = "".join(c for c in text if c != "#" and unicodedata.category(c)[0] != "C")
    title = re.sub(r"\s*\|\s*operator\s*$", "", title).strip()
    if title in {
        "",
        "viewer",
        "operator",
        role,
        "rdp-" + role,
        "operator@" + role,
        "operator@" + role + ": ~",
        "bash",
        "terminal",
    }:
        return ""
    return title[:256]


def severity(value, warning=80, critical=95):
    if value is None:
        return DIM
    return RED if value >= critical else GOLD if value >= warning else TEXT


def phase(age, connected=True, failed=False, recovered=False):
    if not connected:
        return "offline", RED
    if age is None:
        return ("retry", GOLD) if failed else ("pending", DIM)
    if age >= 35:
        return "stale", RED
    if age >= 15 or failed:
        return "stale", GOLD
    return ("back" if recovered else "live"), GREEN


def paint(parts, background=BASE):
    return (
        " ".join(
            f"#[fg={color},bg={background},{'bold' if bold else 'nobold'}]{value}"
            for value, color, bold in parts
            if value
        )
        + "#[default]"
    )


def fit(parts, extras, budget):
    size = width(" ".join(v for v, _, _ in parts))
    for extra in extras:
        if not extra or not extra[0]:
            continue
        need = width(extra[0]) + (1 if parts else 0)
        if size + need <= budget:
            parts.append(extra)
            size += need
    return parts


def field(label, value, unit="%", **thresholds):
    return (
        label + ("–" if value is None else str(value) + unit),
        severity(value, **thresholds),
        False,
    )


def metric(symbol, content, value, warning=80, critical=95):
    color = severity(value, warning, critical)
    return symbol + " " + content, COLORS[symbol] if color == TEXT else color, False


def heading(
    role,
    columns,
    sample,
    age,
    tick,
    title="",
    connected=True,
    failed=False,
    recovered=False,
    polling=False,
):
    # tmux reserves cells at each side of a border label for the frame.
    budget = max(8, columns - 6)
    status, color = phase(age, connected, failed, recovered)
    age_text = "" if age is None or not connected else f" {min(999, int(age))}s"
    if budget < 25:
        age_text = ""
    spinner = SPIN[tick % len(SPIN)] if polling else "●" if color == GREEN else "○"
    app = application(title, role)
    space = budget - width(status + age_text) - width(role) - width(spinner) - 2
    if space < 0:
        return paint(
            [
                (role.upper(), ACCENT[role], True),
                (clip(status, budget - len(role) - 1), color, False),
            ]
        )
    identity = role.upper()
    if space >= width(app) + 12:
        identity = "operator@" + identity
    elif space >= width(app) + 6:
        identity = "o…@" + identity
    parts = [
        (identity, ACCENT[role], True),
        (spinner + " " + status + age_text, color, False),
    ]
    room = budget - width(" ".join(v for v, _, _ in parts))
    if app and room >= 4:
        title = ("✦ " if room >= width(app) + 3 else "") + app
        parts.append((clip(title, room - 1), LILAC, True))
    if sample and connected:
        memory = sample.get("memory")
        avail = sample["availableMiB"]
        used = sample["usedMiB"]
        total = sample["totalMiB"]
        cpu = sample.get("cpu")
        temp = sample.get("temperature")
        disk = sample.get("disk")
        remaining = budget - width(" ".join(v for v, _, _ in parts))
        compact = remaining < 65
        pct = lambda n: "–" if n is None else f"{n}%"
        available = f"{avail}M" if avail < 1024 else f"{avail / 1024:.1f}G"
        cold = "–" if temp is None else f"{temp}°C"
        details = [
            metric("⚙", ("" if compact else "CPU ") + pct(cpu), cpu),
            metric(
                "▰",
                (
                    f"{pct(memory)}"
                    if remaining < 33
                    else f"{pct(memory)} {used / 1024:.1f}G"
                )
                if compact
                else f"RAM {used / 1024:.1f}/{total / 1024:.1f}G",
                memory,
            ),
            (
                available + (" avail" if remaining >= 36 else " av"),
                severity(memory),
                False,
            ),
            metric("💾", ("" if compact else "DISK ") + pct(disk), disk),
            (f"{sample['freeGiB']:g}G free", DIM, False),
            metric("🌡", ("" if compact else "TEMP ") + cold, temp, 80, 90),
        ]
        fit(parts, details, budget)
    return paint(parts, TINT[role])


def services(role, data, columns, connected):
    items = [(role.upper(), ACCENT[role], True)]
    if not connected or not data:
        return paint(fit(items, [("unavailable", GOLD, False)], columns), TINT[role])
    ready = data.get("node")
    pods = data.get("pods")
    node = "ready" if ready else "down" if ready is False else "–"
    summary = f"K3s {node}" + (f" {pods[0]}/{pods[1]}" if pods else "")
    extra = [(summary, GREEN if ready and pods and pods[0] == pods[1] else GOLD, False)]
    if role == "left":
        lf = data.get("langfuse")
        extra += [
            (
                "Langfuse " + ("ready" if lf else "down" if lf is False else "–"),
                GREEN if lf else GOLD,
                False,
            )
        ]
    else:
        for engine in ("docker", "podman"):
            rows = data.get(engine)
            extra.append(
                (
                    engine.title()
                    + " "
                    + (str(len(rows)) if rows is not None else "–"),
                    TEXT if rows else GOLD,
                    False,
                )
            )
        for label, key in [("VM", "qemu"), ("Slots", "slots")]:
            number = data.get(key)
            extra.append(
                (label + " " + ("–" if number is None else str(number)), TEXT, False)
            )
    return paint(fit(items, extra, columns), TINT[role])


def footer(columns, samples, live):
    if columns < 57:
        return paint(
            fit([("SSH", CYAN, True)], [("Alt+← →  panes", DIM, False)], columns)
        )
    half = (columns - 4) // 2
    left = services("left", samples.get("left"), half, live["left"])
    right = services("right", samples.get("right"), half, live["right"])
    result = left + "   " + right
    spare = columns - width(re.sub(r"#\[[^]]*\]", "", result)) - 3
    host = (samples.get("right") or {}).get("host") if live["right"] else None
    gpu = (host or {}).get("gpu", {})
    runners = (host or {}).get("runnerVMs")
    options = [
        ("STRIX", CYAN, True),
        metric(
            "🎮",
            "GPU " + (str(gpu["load"]) + "%" if gpu.get("load") is not None else "–"),
            gpu.get("load"),
        ),
        (
            "🏃 Runners " + (str(runners) if runners is not None else "–"),
            COLORS["🏃"] if runners is not None else DIM,
            False,
        ),
        field(
            "CPU ", (host or {}).get("cpuTemperature"), "°C", warning=80, critical=90
        ),
        ("Alt+← →  panes", DIM, False),
    ]
    if spare >= 15:
        result += "   " + paint(fit([], options, spare))
    return result
