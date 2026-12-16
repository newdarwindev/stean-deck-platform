"""Run a bounded, read-only report using the enrolled monitor project in this guest."""

from datetime import datetime, timezone, timedelta
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import socket
import statistics
import sys
from urllib.parse import urlencode

REPORTS = {
    "summary": "Conversation sample",
    "health": "API health",
    "ready": "Web readiness",
    "traces": "Distinct traces",
    "sessions": "Distinct sessions",
    "roots": "Top-level observations",
    "environments": "Environment count",
    "generations": "Generation count",
    "spans": "Span count",
    "tools": "Tool calls and failures",
    "errors": "Errors by observation",
    "warnings": "Warnings by observation",
    "latency": "Median and p95 duration in ms",
    "ttft": "Time to first token in ms",
    "tokens": "Generation token totals",
    "input": "Input tokens per generation",
    "output": "Output tokens per generation",
    "pricing": "Priced generation coverage",
    "cost": "Recorded generation cost in USD",
    "models": "Distinct model count",
    "recent": "Observations in the last five minutes",
    "hour": "Observations in the last hour",
    "coverage": "Generations with usage",
    "pending": "Observations without an end time",
    "links": "Parent links in the sample",
    "tool-time": "Tool duration in ms",
    "mix": "Generations, spans and tools",
    "freshness": "Newest observation age in seconds",
    "diagnostics": "LEFT · Diagnostics sample",
    "archive": "LEFT · Archive sample",
}
PROJECTS = {"diagnostics": "diagnostics.json", "archive": "archive.json"}
LIMIT = 100


def numbers(rows, key):
    return [
        r[key]
        for r in rows
        if type(r.get(key)) in (float, int) and math.isfinite(r[key])
    ]


def distribution(values):
    if not values:
        return {"samples": 0}
    return {
        "samples": len(values),
        "median": round(statistics.median(values), 3),
        "p95": round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 3),
    }


def duration(rows, key="latency"):
    return distribution([x * 1000 for x in numbers(rows, key)])


def summary(name, rows, now):
    def distinct(field):
        return len({row[field] for row in rows if row.get(field)})

    def kind(label):
        return [row for row in rows if row.get("type") == label]

    generations, tools, spans = kind("GENERATION"), kind("TOOL"), kind("SPAN")
    if name in ("summary", "archive", "diagnostics", "hour", "recent"):
        return {
            "observations": len(rows),
            "traces": distinct("traceId"),
            "generations": len(generations),
        }
    if name in ("traces", "sessions", "environments", "models"):
        field = {
            "traces": "traceId",
            "sessions": "sessionId",
            "environments": "environment",
            "models": "model",
        }[name]
        return {name: distinct(field)}
    if name == "roots":
        return {"roots": sum(bool(r.get("isRootObservation")) for r in rows)}
    if name == "generations":
        return {
            "generations": len(generations),
            "with_model": sum(bool(r.get("model")) for r in generations),
        }
    if name == "spans":
        return {
            "spans": len(spans),
            "finished": sum(bool(r.get("endTime")) for r in spans),
        }
    if name == "tools":
        return {
            "tools": len(tools),
            "failed": sum(r.get("level") == "ERROR" for r in tools),
        }
    if name in ("errors", "warnings"):
        return {name: sum(row.get("level") == name[:-1].upper() for row in rows)}
    if name == "latency":
        return duration(rows)
    if name == "ttft":
        return duration(generations, "timeToFirstToken")
    if name == "tool-time":
        return duration(tools)
    if name in ("input", "output"):
        return distribution(numbers(generations, name + "Usage"))
    if name == "tokens":
        return {
            label: sum(values) if values else None
            for label in ("input", "output", "total")
            for values in [numbers(generations, label + "Usage")]
        }
    if name in ("pricing", "coverage"):
        key = "totalCost" if name == "pricing" else "totalUsage"
        return {
            "reported": len(numbers(generations, key)),
            "generations": len(generations),
        }
    if name == "cost":
        costs = numbers(generations, "totalCost")
        return {"priced": len(costs), "usd": round(sum(costs), 9) if costs else None}
    if name == "pending":
        return {"unfinished": sum(not r.get("endTime") for r in rows)}
    if name == "links":
        ids = {r.get("id") for r in rows}
        links = [r["parentObservationId"] for r in rows if r.get("parentObservationId")]
        return {
            "children": len(links),
            "parents_in_sample": sum(link in ids for link in links),
        }
    if name == "mix":
        return {
            "generations": len(generations),
            "spans": len(spans),
            "tools": len(tools),
            "other": len(rows) - len(generations) - len(spans) - len(tools),
        }
    if name == "freshness":
        starts = [
            datetime.fromisoformat(r["startTime"].replace("Z", "+00:00"))
            for r in rows
            if r.get("startTime")
        ]
        return {
            "age_seconds": round((now - max(starts)).total_seconds(), 1)
            if starts
            else None
        }
    raise ValueError("Unrecognized report")


def query(name, project, now):
    if name not in REPORTS or project.origin not in {
        "https://localhost:8443",
        "https://left:8443",
    }:
        raise ValueError("Unexpected project or report")
    project.verify()
    if name in {"health", "ready"}:
        return {name: int(project.page("/api/public/" + name).get("status") == "OK")}
    since = timedelta(minutes={"recent": 5, "hour": 60}.get(name, 60 * 24))
    params = {
        "fields": "core,basic,time,model,usage,metrics,trace_context",
        "limit": LIMIT,
        "fromStartTime": (now - since).isoformat(),
        "toStartTime": now.isoformat(),
    }
    if name == "archive":
        del params["fromStartTime"]
    page = project.page("/api/public/v2/observations?" + urlencode(params))
    rows = page["data"]
    if len(rows) > LIMIT or any(r["projectId"] != project.project for r in rows):
        raise ValueError("Wrong observation set")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring"))
    from observations_api import retired_sample

    rows = [row for row in rows if not retired_sample(row)]
    metrics = summary(name, rows, now)
    return {"rows": len(rows), "more": int(bool(page["meta"].get("cursor"))), **metrics}


def read(name):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring"))
    from observations_api import Project

    file = PROJECTS.get(name, "monitor.json")
    path = Path.home() / ".config/stean" / file
    if (
        name not in REPORTS
        or path.is_symlink()
        or path.stat().st_mode & 0o077
        or path.stat().st_uid != os.getuid()
    ):
        raise ValueError("No enrolled private profile")
    return query(name, Project(file), datetime.now(timezone.utc))


def result(name, role, output):
    prefix = f"STEAN-REPORT {name} {role} "
    if output.startswith(prefix) and len(output) < 512:
        try:
            data = json.loads(output[len(prefix) :])
            if (
                data
                and isinstance(data, dict)
                and all(
                    k in LABELS
                    and (v is None or type(v) in (float, int) and abs(v) < 1e17)
                    for k, v in data.items()
                )
            ):
                scope = {"hour": "1 h", "recent": "5 min", "archive": "archive"}.get(
                    name, "24 h"
                )
                stamp = datetime.now(timezone.utc).strftime("%H:%M UTC")
                more = data.pop("more", 0)
                rows = data.pop("rows", None)
                line = f"{scope} · {rows} rows" if rows is not None else "API"
                if more:
                    line += " · first page only"
                fields = [
                    f"{k.replace('_', ' ')}  {v if v is not None else 'unavailable'}"
                    for k, v in data.items()
                ]
                return (
                    f"**{REPORTS[name]}** · {role.upper()} · {stamp}  \n{line}  \n"
                    + " · ".join(fields)
                )
        except (ValueError, TypeError, OverflowError):
            pass
    return "Langfuse data unavailable. Check the project profile and API connection."


LABELS = set(
    """rows more health ready observations traces generations sessions environments models
roots with_model spans finished tools failed warnings errors samples median p95 input output total
reported priced usd unfinished children parents_in_sample other age_seconds""".split()
)


if __name__ == "__main__":
    role = socket.gethostname().partition(".")[0]
    name = sys.argv[1]
    if (
        role not in ("left", "right")
        or name not in REPORTS
        or (name in PROJECTS and role != "left")
    ):
        sys.exit("Report unavailable on this guest")
    try:
        values = read(name)
        print(
            f"STEAN-REPORT {name} {role} "
            + json.dumps(values, allow_nan=False, separators=(",", ":"))
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        HTTPException,
        AttributeError,
        OverflowError,
    ):
        sys.exit("Langfuse report unavailable")
