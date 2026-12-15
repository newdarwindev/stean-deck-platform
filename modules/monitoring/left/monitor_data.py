"""Normalize Stean's two telemetry envelopes before rendering pinned monitor rows."""

from datetime import datetime, timedelta
import json
from urllib.parse import quote

from activity import key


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


def recent(client, environment, latest):
    kwargs = {}
    if latest:
        start = datetime.fromisoformat(latest.replace("Z", "+00:00")) - timedelta(
            days=30
        )
        kwargs["fromStartTime"] = start.isoformat()
    return [
        normalize(row, client, environment)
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
