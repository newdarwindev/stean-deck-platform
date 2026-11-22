"""Map Langfuse wire fields and associated tool spans to display cells."""

from datetime import datetime, timezone
import json
from pathlib import Path

COLUMNS = json.loads(Path(__file__).with_name("columns.json").read_text())
ALIASES = {
    "@turns": "session_turns",
    "@completed": "session_completed_turns",
    "@tokens": "session_tokens",
    "@last": "last_reply_line",
    "@chat": "chat_name",
    "@input": "session_input_tokens",
    "@output": "session_output_tokens",
    "@tool_count": "tool_call_count",
    "@tool_name": "tool_name",
    "@call_id": "call_id",
    "@codex_model": "model",
    "@model_provider": "model_provider",
    "@cli_version": "cli_version",
    "@thread_id": "thread_id",
    "@turn_id": "turn_id",
    "@aborted": "aborted",
}


def payload(value):
    if isinstance(value, str) and value.lstrip().startswith(("{", "[", '"')):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            return value
    return value


def preview(value, role):
    value = payload(value)
    if isinstance(value, dict):
        if "messages" in value:
            value = value["messages"]
        else:
            return value.get("content", value.get("text", value))
    if isinstance(value, list):
        for item in reversed(value):
            if isinstance(item, dict) and item.get("role") == role:
                return item.get("content", item.get("text"))
    return value


def metadata(row):
    data = payload(row.get("metadata"))
    if not isinstance(data, dict):
        return {}
    return {
        **{
            key.removeprefix("attributes."): value
            for key, value in data.items()
            if key.startswith("attributes.")
        },
        **data,
    }


def linked(row, tools):
    if row.get("type") == "TOOL":
        return [row]
    return tools.get((row.get("traceId"), row.get("id")), [])


def tool_details(rows):
    return [
        {
            "name": metadata(row).get("codex.tool_name") or row.get("name"),
            "arguments": payload(row.get("input")),
            "result": payload(row.get("output")),
        }
        for row in rows
    ]


def format_cell(key, value):
    if value is None:
        return ""
    if key.endswith("Time") or key in ("createdAt", "updatedAt"):
        try:
            instant = datetime.fromisoformat(value)
            if instant.tzinfo is None:
                instant = instant.replace(tzinfo=timezone.utc)
            return instant.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            pass
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)[:240] if value else ""
    return str(value).replace("\n", " ")[:240]


def cells(row, tools):
    meta = metadata(row)
    associated = tool_details(linked(row, tools))
    root_turn = not row.get("parentObservationId") or row.get("name") == "Codex Turn"
    detail = {key: meta.get("codex." + field) for key, field in ALIASES.items()}
    cwd = meta.get("codex.cwd") or meta.get("cwd")
    if associated and detail["@tool_count"] is None:
        detail["@tool_count"] = len(associated)
    detail.update(
        {
            "@user_message": preview(row.get("input"), "user") if root_turn else None,
            "@reply": preview(row.get("output"), "assistant") if root_turn else None,
            "@host": meta.get("codex.host")
            or meta.get("host.name")
            or meta.get("host"),
            "@directory": meta.get("codex.directory")
            or (Path(str(cwd)).name if cwd else ""),
            "@codex_context": " · ".join(
                text
                for text in (
                    f"Step {meta['codex.step_index']}"
                    if meta.get("codex.step_index") is not None
                    else "",
                    str(meta.get("codex.reasoning_effort") or ""),
                    "Aborted" if detail["@aborted"] is True else "",
                )
                if text
            ),
            "@tool_calls": [item["name"] for item in associated],
            "@tool_results": [
                item["result"] for item in associated if item["result"] is not None
            ],
        }
    )
    return [
        format_cell(key, detail.get(key) if key.startswith("@") else row.get(key))
        for key, _, _ in COLUMNS
    ]


def index(rows):
    grouped = {}
    for row in rows:
        if row.get("parentObservationId") and row.get("type") == "TOOL":
            grouped.setdefault(
                (row.get("traceId"), row["parentObservationId"]), []
            ).append(row)
    for items in grouped.values():
        items.sort(key=lambda item: item.get("startTime") or "")
    return grouped
