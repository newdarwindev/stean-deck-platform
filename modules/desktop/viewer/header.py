"""Cell-budgeted tmux headings. No untrusted title is parsed as a tmux format."""

import re
import unicodedata

CYAN = "#59ceff"
GREEN = "#6cddb5"
RED = "#ff8497"
GOLD = "#f7c76b"
TEXT = "#e0eafd"
DIM = "#a3b6ce"
LILAC = "#d3b6ff"
BASE = "#132238"
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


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


def paint(parts):
    return (
        " ".join(
            f"#[fg={color},bg={BASE},{'bold' if bold else 'nobold'}]{value}"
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
    parts = [
        (role.upper(), CYAN, True),
        (spinner + " " + status + age_text, color, False),
    ]
    if budget < 16:
        parts[1] = (clip(status, budget - len(role) - 1), color, False)
    app = application(title, role)
    if app:
        left = budget - width(" ".join(v for v, _, _ in parts)) - 1
        if left >= 4:
            parts.append((clip(app, left), LILAC, True))
    if sample and connected:
        memory = sample.get("memory")
        avail = sample["availableMiB"]
        used = sample["usedMiB"]
        total = sample["totalMiB"]
        details = [
            field("CPU ", sample.get("cpu")),
            (f"RAM {used / 1024:.1f}/{total / 1024:.1f}G", severity(memory), False),
            (
                f"{avail}M avail" if avail < 1024 else f"{avail / 1024:.1f}G avail",
                severity(memory),
                False,
            ),
            field("DISK ", sample.get("disk")),
            (f"{sample['freeGiB']:g}G free", DIM, False),
            field("TEMP ", sample.get("temperature"), "°C", warning=80, critical=90),
        ]
        if budget < 62:
            details[1] = field("MEM ", memory)
        fit(parts, details, budget)
    return paint(parts)


def services(role, data, columns, connected):
    items = [(role.upper(), CYAN, True)]
    if not connected or not data:
        return paint(fit(items, [("unavailable", GOLD, False)], columns))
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
    return paint(fit(items, extra, columns))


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
        field("GPU ", gpu.get("load")),
        ("Runners " + (str(runners) if runners is not None else "–"), TEXT, False),
        field(
            "CPU ", (host or {}).get("cpuTemperature"), "°C", warning=80, critical=90
        ),
        ("Alt+← →  panes", DIM, False),
    ]
    if spare >= 15:
        result += "   " + paint(fit([], options, spare))
    return result
