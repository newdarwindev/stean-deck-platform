"""Roll up the sampled trace children for browsing, retaining the raw rows for detail."""

from datetime import datetime, timezone
import re
from observation_table import (
    cell_text,
    message_preview,
    observation_metadata,
    observation_tools,
    structured_payload,
    tool_details,
    tools_by_parent,
)


def key(row):
    return "/".join(str(row.get(k, "")) for k in ("projectId", "traceId", "id"))


def scope(row):
    return row.get("projectId"), row.get("traceId")


def short_time(iso):
    try:
        stamp = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
        return stamp.strftime("%H:%M:%S")
    except (AttributeError, ValueError):
        return "—"


def summary(rows):
    tools = tools_by_parent(rows)
    roots = [
        r
        for r in rows
        if r.get("isRootObservation") or not r.get("parentObservationId")
    ]
    # An isolated child at a page boundary is still available under All fields.
    visible = roots if roots else rows
    result = []
    for row in visible:
        meta = observation_metadata(row)
        query = (
            message_preview(row.get("input"), "user")
            or row.get("traceName")
            or row.get("name")
        )
        reply = message_preview(row.get("output"), "assistant") or row.get(
            "statusMessage"
        )
        host = (
            meta.get("codex.host") or meta.get("host.name") or meta.get("service.name")
        )
        calls = observation_tools(row, tools)
        action = " · ".join(item[0] for item in calls if item[0])
        if not action and row.get("type") == "TOOL":
            action = row.get("name")
        result.append(
            (
                key(row),
                [
                    short_time(row.get("startTime")),
                    cell_text("", host),
                    cell_text("", query),
                    cell_text("", action or row.get("type")),
                    re.sub(r"\*\*(.+?)\*\*", r"\1", cell_text("", reply)),
                ],
            )
        )
    return result


def detail(row, rows):
    related = [other for other in rows if scope(other) == scope(row)]
    related.sort(key=lambda r: r.get("startTime", ""))
    tools = tool_details(observation_tools(row, tools_by_parent(related)))
    chat = []
    for label, field, author in (
        ("User", "input", "user"),
        ("Reply", "output", "assistant"),
    ):
        text = message_preview(row.get(field), author)
        if text:
            chat.append(label + "\n" + text)
    if not chat:
        chat = [row.get("traceName") or row.get("name") or "No message body"]
    events = [
        dict(
            time=short_time(record.get("startTime")),
            name=record.get("name"),
            type=record.get("type"),
            tokens=record.get("usageDetails"),
            input=structured_payload(record.get("input")),
            output=structured_payload(record.get("output")),
        )
        for record in related
    ]
    return "\n\n".join(chat), tools, events
