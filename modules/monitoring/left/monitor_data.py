"""Normalize Stean's two telemetry envelopes before rendering pinned monitor rows."""

from datetime import datetime, timedelta
import json
import zlib
from urllib.parse import quote

from activity import key


# Widths for a compact RDP viewport. All additional API fields remain scrollable.
LEADING = (
    ("startTime", "UTC", 66),
    ("environment", "Environment", 94),
    ("level", "Level", 38),
    ("@host", "Host", 40),
    ("traceName", "Trace", 74),
    ("name", "Observation", 90),
    ("@user_message", "Message", 78),
    ("@tool_calls", "Tool calls", 87),
    ("@tool_results", "Results", 87),
    ("@codex_context", "Context", 54),
    ("@reply", "Reply", 73),
    ("totalUsage", "Tokens", 44),
)


def fit_columns(width, columns=LEADING):
    """Show readable fields from the current environment before secondary detail.

    The native table remains horizontally scrollable. Larger monitors also show
    the repeated environment and trace names beside each observation.
    """
    by_name = {key: (title, size) for key, title, size in columns}
    if width >= 880:
        ordered = list(by_name)
    elif width >= 645:
        ordered = [
            "startTime",
            "@host",
            "level",
            "name",
            "@user_message",
            "@tool_calls",
            "@tool_results",
            "@reply",
            "totalUsage",
        ]
    else:
        ordered = [
            "startTime",
            "@host",
            "name",
            "@tool_calls",
            "@tool_results",
            "totalUsage",
        ]
    total = sum(by_name[key][1] for key in ordered)
    scale = max(1, width / total)
    widths = [(key, by_name[key][0], int(by_name[key][1] * scale)) for key in ordered]
    key, title, size = widths[-1]
    widths[-1] = (key, title, size + max(0, width - sum(row[2] for row in widths)))
    return widths + [
        (key, title, size) for key, title, size in columns if key not in ordered
    ]


def recovered_exit(services, now):
    """Qualify the upstream last-exit label only with fresh readiness evidence."""
    try:
        checked = datetime.fromisoformat(services["time"].replace("Z", "+00:00"))
        if not 0 <= (now - checked).total_seconds() < 90:
            return None
        name, stamp, reason, code = max(services["events"], key=lambda row: row[1])
        when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        ready = [row[5] for row in services["containers"] if row[0] == name]
        if not ready or not all(ready) or when > checked:
            return None
        if name == "Web" and (
            services["ready"][1] != 200 or services["health"][1] != 200
        ):
            return None
        return f"✓ {name} recovered · previous exit {code} · {stamp}"
    except (AttributeError, ValueError, TypeError, IndexError, KeyError):
        return None


def health_rows(report, age):
    """Return concise, fresh readings for the spare space below the launchers."""
    if not 0 <= age < 120:
        return [("Health feed", "stale", "warning")]
    services = report.get("services") or {}
    ready = (services.get("ready") or [None])[-1]
    rows = [
        (
            "Langfuse",
            "ready"
            if ready == 200
            else ("HTTP " + str(ready) if ready else "unavailable"),
            "live" if ready == 200 else "warning",
        )
    ]
    for source, caption in (("sourceQueue", "Source"), ("ingestionQueue", "Collector")):
        queue = report.get(source) or {}
        diagnostics = queue.get("diagnostics") or {}
        values = [item.get("percent") for item in (queue, diagnostics)]
        if any(not isinstance(n, (float, int)) or not 0 <= n <= 100 for n in values):
            rows.append((caption, "unavailable", "muted"))
        else:
            peak = max(values)
            rows.append(
                (
                    caption,
                    f"{peak:.1f}% full",
                    "danger" if peak >= 95 else "warning" if peak >= 70 else "live",
                )
            )
    volume = report.get("volume") or {}
    used = volume.get("usedBytes")
    if isinstance(used, int) and used >= 0:
        rows.append(
            (
                "Objects",
                f"{used / 2**20:.1f} MiB",
                "warning" if volume.get("moveTo50GiDue") else "accent",
            )
        )
    return rows


def strip_height(height):
    """Always show complete thread tracks within the host card viewport."""
    count = min(5, max(1, (height // 8 - 32) // 16))
    return 32 + count * 16


def host_order(group):
    return (group["host"] == "unknown host", group["host"], group["model"])


def activity_label(caption, hosts):
    if "unknown host" not in hosts:
        return caption
    count = len(hosts) - 1
    return caption.replace(f"{len(hosts)} hosts", f"{count} known")


def index_tools(rows, direct):
    """Also associate a tool nested under a generation with its parent turn."""
    groups = direct(rows)
    parents = {
        (r["projectId"], r["traceId"], r["id"]): r.get("parentObservationId")
        for r in rows
    }
    for (project, trace, child), tools in list(groups.items()):
        visited = {child}
        parent = parents.get((project, trace, child))
        while parent and parent not in visited:
            visited.add(parent)
            linked = groups.setdefault((project, trace, parent), [])
            seen = {r["id"] for r in linked}
            linked.extend(t for t in tools if t["id"] not in seen)
            linked.sort(key=lambda r: r.get("startTime") or "")
            parent = parents.get((project, trace, parent))
    return groups


def normalize(row, client, environment):
    if row.get("projectId") != client.project or row.get("environment") != environment:
        raise ValueError("Unexpected observation identity")
    raw = row.get("metadata")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    metadata = {}
    if isinstance(raw, dict):
        metadata.update(
            {
                k.removeprefix("attributes."): v
                for k, v in raw.items()
                if k.startswith("attributes.")
            }
        )
        metadata.update(raw)
    if not metadata.get("codex.host") and metadata.get("host.name"):
        metadata["codex.host"] = metadata["host.name"]
    return dict(
        row,
        metadata=metadata,
        _raw_metadata=row.get("metadata"),
        _key=key(row),
        _trace_url=f"{client.trace_url}/{quote(row['traceId'], safe='')}",
    )


def compact(row):
    """Keep the table preview and a lossless copy of long model histories.

    Turns and tools stay verbatim for the upstream activity and tool renderers.
    Generation input is often the entire conversation repeated for every step.
    """
    value = row.get("input")
    if (
        row.get("type") != "GENERATION"
        or not isinstance(value, str)
        or len(value) < 4096
    ):
        return row
    return dict(
        row, input=value[:1024] + "…", _history=zlib.compress(value.encode("utf-8"), 1)
    )


def complete(row):
    if "_history" not in row:
        return row
    result = row.copy()
    result["input"] = zlib.decompress(result.pop("_history")).decode("utf-8")
    return result


def unchanged(previous, summary):
    keys = ("projectId", "environment", "traceId", "id", "updatedAt")
    return len(previous) == len(summary) and all(
        all(row.get(key) and row[key] == old.get(key) for key in keys)
        for old, row in zip(previous, summary)
    )


def recent(client, environment, latest, previous=None):
    kwargs = {}
    if latest:
        start = datetime.fromisoformat(latest.replace("Z", "+00:00")) - timedelta(
            days=30
        )
        kwargs["fromStartTime"] = start.isoformat()
    if previous:
        # Poll the actual page in this project. New, changed, reordered or
        # missing observations trigger a full read before advancing the cache.
        summary = client.observations(environment, fields="core,basic,time", **kwargs)
        if unchanged(previous, summary):
            return previous
    return [
        compact(normalize(row, client, environment))
        for row in client.observations(environment, **kwargs)
    ]


def opening(inventory, remembered):
    if remembered in inventory:
        return remembered
    if "codex-cli-direct" in inventory:
        return "codex-cli-direct"
    return max(inventory, key=lambda k: inventory[k].get("latest", ""), default=None)


def current(snapshot, now, ttl):
    return snapshot.get("status") == "OK" and 0 <= now - snapshot["checked"] < ttl


def reading(file):
    try:
        data = json.loads(file.read_bytes())
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}
