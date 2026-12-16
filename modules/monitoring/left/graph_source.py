"""Project-safe aggregate feed for the packaged monitor. No SQL or kubectl in the GUI."""

import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

HOME = Path("/var/lib/stean-graphs")
BINDING = Path("/var/lib/stean-health/cluster.uid")
ERRORS = (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError)
FIELDS = {
    "threads": (
        "host",
        "model",
        "project",
        "thread",
        "bucket",
        "observations",
        "latest",
    ),
    "history": ("bucket", "host", "traces"),
}


def checked_cluster():
    expected = BINDING.read_text().strip()
    if not expected or socket.gethostname() != "left":
        raise ValueError("This collector only reads the bound left cluster")
    actual = subprocess.check_output(
        [
            "kubectl",
            "--request-timeout=4s",
            "get",
            "namespace",
            "kube-system",
            "-o",
            "jsonpath={.metadata.uid}",
        ],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=6,
        text=True,
    ).strip()
    if actual != expected:
        raise ValueError("Unexpected cluster identity")


def query_text(query):
    """Support direct observations and OTel's attributes.* names in the same buckets."""
    for name in ("codex.host", "codex.model", "codex.thread_id"):
        field = f"metadata_values[indexOf(metadata_names, '{name}')]"
        otel = f"metadata_values[indexOf(metadata_names, 'attributes.{name}')]"
        query = query.replace(field, f"if(empty({field}), {otel}, {field})")
    query = query.replace(
        "WHERE is_deleted = 0",
        "WHERE is_deleted = 0 AND NOT (project_id = 'conversations' AND environment = 'codex-cli-direct' AND ifNull(session_id,'') IN ('session-left', 'session-right'))",
    )
    return query.replace(
        "has(metadata_names, 'codex.host')",
        "hasAny(metadata_names, ['codex.host', 'attributes.codex.host'])",
    )


def projection(kind, record):
    result = {}
    for key in FIELDS[kind]:
        value = record[key]
        if key in ("thread", "project"):
            # Aggregate independent identities without disclosing original IDs.
            value = hashlib.sha256(str(value).encode()).hexdigest()[:20]
        elif key == "host":
            value = str(value).strip('"')
            value = value if value in ("left", "right") else ""
        elif key == "model":
            value = str(value).strip('"')
            if not re.fullmatch(r"[\w./+:-]{1,80}", value):
                value = ""
        else:
            value = int(value)
            if value < 0:
                raise ValueError("Negative measurement")
        result[key] = value
    return result


def sample(kind, query, now):
    checked_cluster()
    if kind == "threads":
        since, until = now - 300, now + 1
    else:
        until = now // 300 * 300
        since = until - 6 * 3600
    data = subprocess.check_output(
        [
            "kubectl",
            "--request-timeout=9s",
            "-n",
            "stean",
            "exec",
            "sts/langfuse-clickhouse-0-0",
            "--",
            "clickhouse-client",
            "--readonly",
            "1",
            "--max_threads",
            "1",
            "--max_memory_usage",
            "134217728",
            "--max_execution_time",
            "5",
            "--max_result_rows",
            "4096",
            "--max_result_bytes",
            "2097152",
            "--format",
            "JSONEachRow",
            f"--param_since={since * 1000000}",
            f"--param_until={until * 1000000}",
            "--query",
            query_text(query),
        ],
        timeout=11,
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    rows = [projection(kind, json.loads(row)) for row in data.splitlines()]
    return {
        "rows": rows,
        "end": until if kind == "history" else now,
        "checked": now,
        "status": "OK",
    }


def publish(name, value):
    temp = HOME / (name + ".tmp")
    temp.write_text(json.dumps(value, separators=(",", ":")))
    temp.chmod(0o640)
    temp.replace(HOME / (name + ".json"))


def poll(name, query, failures):
    now = int(time.time())
    try:
        publish(name, sample(name, query, now))
        return 0, 5 if name == "threads" else 60
    except ERRORS:
        # Preserve the last successful timestamp and rows for a stale presentation.
        try:
            previous = json.loads((HOME / (name + ".json")).read_text())
        except (OSError, ValueError):
            previous = {}
        publish(name, dict(previous, status="Activity unavailable"))
        return failures + 1, min(300, 30 * 2 ** min(failures, 4))


def run():
    sys.path.insert(0, "/opt/stean/packaged/langfuse-monitor")
    from host_activity import ACTIVITY_QUERY
    from trace_activity import TRACE_ACTIVITY_QUERY

    jobs = {"threads": ACTIVITY_QUERY, "history": TRACE_ACTIVITY_QUERY}
    due = dict.fromkeys(jobs, 0)
    failures = dict.fromkeys(jobs, 0)
    while True:
        for name, query in jobs.items():
            start = time.monotonic()
            if start >= due[name]:
                failures[name], delay = poll(name, query, failures[name])
                due[name] = max(start + delay, time.monotonic() + 1)
        time.sleep(max(0.2, min(due.values()) - time.monotonic()))


if __name__ == "__main__":
    os.umask(0o077)
    run()
