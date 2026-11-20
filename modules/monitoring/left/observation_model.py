"""Map Langfuse wire fields and associated tool spans to display cells."""

import json
from pathlib import Path

COLUMNS = json.loads(Path(__file__).with_name("columns.json").read_text())


def cells(row, tools):
    meta = row.get("metadata") or {}
    if not isinstance(meta, dict):
        meta = {}
    cwd = meta.get("codex.cwd") or meta.get("cwd") or ""
    associated = tools.get((row.get("traceId"), row.get("id")), [])
    if row.get("type") == "TOOL":
        associated = [row]
    defined = {
        "@user_message": row.get("input"),
        "@reply": row.get("output"),
        "@host": meta.get("host.name") or meta.get("host"),
        "@directory": Path(str(cwd)).name,
        "@codex_context": meta.get("codex.context"),
        "@tool_calls": [t.get("name") for t in associated],
        "@tool_results": [t.get("output") for t in associated],
        "@tool_count": len(associated),
        "@last": meta.get("codex.last_reply_line"),
        "@chat": meta.get("codex.chat_name"),
    }

    def small(v):
        if v is None:
            return ""
        if isinstance(v, (dict, list)):
            return json.dumps(v, ensure_ascii=False)[:240]
        return str(v).replace("\n", " ")[:240]

    return [
        small(
            defined.get(k, meta.get("codex." + k[1:]))
            if k.startswith("@")
            else row.get(k)
        )
        for k, _, _ in COLUMNS
    ]


def index(rows):
    grouped = {}
    for row in rows:
        if row.get("parentObservationId") and row.get("type") == "TOOL":
            grouped.setdefault(
                (row.get("traceId"), row["parentObservationId"]), []
            ).append(row)
    for items in grouped.values():
        items.sort(key=lambda item: item.get("startTime", ""))
    return grouped
