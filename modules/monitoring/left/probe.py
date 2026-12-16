"""Read a persisted Codex CLI turn with a generation from each Stean desktop."""

import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from observations_api import Project


def attributed(row, role):
    meta = row.get("metadata") or {}
    return (
        row.get("projectId") == "conversations"
        and row.get("environment") == "codex-cli-direct"
        and meta.get("codex.host") == role
        and bool(row.get("sessionId"))
        and row["sessionId"] == meta.get("codex.thread_id")
        and bool(meta.get("codex.cli_version"))
        and bool(meta.get("codex.turn_id"))
    )


def verify(project):
    project.verify()
    if project.project != "conversations":
        raise ValueError("Expected the installed Conversations project")
    params = dict(
        environment="codex-cli-direct",
        limit=200,
        fields="core,basic,metadata,trace_context,usage",
    )
    result = {}
    roots = {}
    live = set()
    cursors = set()
    for _ in range(100):
        page = project.page("/api/public/v2/observations?" + urlencode(params))
        for row in page["data"]:
            if (
                row.get("projectId") != project.project
                or row.get("environment") != params["environment"]
            ):
                raise ValueError("Unexpected project or environment")
            trace = row["traceId"]
            if not re.fullmatch("[a-f0-9]{32}", trace):
                continue
            if (
                row.get("type") == "GENERATION"
                and row.get("name") == "LLM"
                and row.get("inputUsage")
                and row.get("outputUsage")
            ):
                live.add((trace, row["parentObservationId"], row["sessionId"]))
            if row.get("name") == "Codex Turn" and row.get("isRootObservation"):
                for role in ("left", "right"):
                    if attributed(row, role):
                        roots[trace, row["id"], row["sessionId"]] = role
        for key, role in roots.items():
            if key in live:
                result.setdefault(role, key[0])
        if len(set(result.values())) == 2:
            return result
        cursor = page["meta"].get("cursor")
        if not cursor or cursor in cursors:
            break
        cursors.add(cursor)
        params["cursor"] = cursor
    raise ValueError(
        "Missing attributed Codex CLI history. Run make simulate-codex once to exercise both guests."
    )


if __name__ == "__main__":
    print(json.dumps(verify(Project())))
