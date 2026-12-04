"""Reconcile the original times and identities of a local historical fixture."""

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys
import time
from urllib.request import Request, urlopen
from emit import trace_payload

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring"))
from observations_api import Project

MANIFEST = json.loads(Path(__file__).with_name("history.json").read_text())


def replay(project):
    m = MANIFEST
    end = datetime.fromisoformat(m["completedAt"])
    payload = trace_payload(
        "archive",
        m["trace"],
        m["turn"],
        m["tool"],
        "Historical replay · " + project.project,
        int(end.timestamp()) * 10**9,
        m["environment"],
    )
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if digest != m["payloadSHA256"][project.project]:
        raise ValueError("Historical payload differs from manifest")
    spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]

    def read():
        return project.observations(
            m["environment"],
            traceId=m["trace"],
            fromStartTime=(end - timedelta(days=1)).isoformat(),
        )

    existing = {r["id"] for r in read()}
    ids = {s["spanId"] for s in spans}
    if missing := ids - existing:
        payload["resourceSpans"][0]["scopeSpans"][0]["spans"] = [
            s for s in spans if s["spanId"] in missing
        ]
        with urlopen(
            Request(
                project.origin + "/api/public/otel/v1/traces",
                data=json.dumps(payload).encode(),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Basic " + project.auth,
                },
            ),
            timeout=8,
        ) as res:
            if int(json.load(res).get("partialSuccess", {}).get("rejectedSpans", 0)):
                raise ValueError("Rejected replay spans")
    for attempt in range(30):
        rows = read()
        if {r["id"] for r in rows} == ids:
            break
        time.sleep(2)
    by_id = {r["id"]: r for r in rows}
    assert len(rows) == len(by_id) == m["observations"]
    for span in spans:
        row = by_id[span["spanId"]]
        assert row["traceName"] == "Historical replay · " + project.project
        expected = {a["key"]: a["value"] for a in span["attributes"]}
        for field in ("input", "output"):
            value = row[field]
            if isinstance(value, str):
                value = json.loads(value)
            assert value == json.loads(
                expected["langfuse.observation." + field]["stringValue"]
            )
        assert row["parentObservationId"] == span.get("parentSpanId")
        assert (
            int(datetime.fromisoformat(row["startTime"]).timestamp() * 1000)
            == int(span["startTimeUnixNano"]) // 10**6
        )
    assert sum((r["inputUsage"] or 0) for r in rows) == m["inputTokens"]
    assert sum((r["outputUsage"] or 0) for r in rows) == m["outputTokens"]
    print(project.project, len(rows), "verified ·", len(missing), "submitted")


if __name__ == "__main__":
    # Overlapping IDs are intentional. Each project has its own credentials and readback.
    for config in ("monitor.json", "archive.json"):
        replay(Project(config))
