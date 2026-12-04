"""Verify synthetic turns and tool children have reached persistent project storage."""

from pathlib import Path
import sys
import time
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from observations_api import Project


def verify(project, live_ids):
    for role in ("left", "right"):
        trace = uuid5(NAMESPACE_URL, "stean/linked-sample-v2/" + role).hex
        records = project.observations(
            traceId=trace, fromStartTime="1970-01-01T00:00:00Z"
        )
        rows = {r["name"]: r for r in records if r["traceId"] == trace}
        root, child = rows["Codex Turn"], rows["fixture-read"]
        if not (
            root["sessionId"] == "session-" + role
            and root["traceName"] == "Isolated smoke " + role
            and rows["Fixture generation"]["parentObservationId"] == root["id"]
            and child["parentObservationId"] == rows["Fixture generation"]["id"]
        ):
            raise ValueError("Incomplete turn for " + role)
    for role, trace in zip(("left", "right"), live_ids):
        rows = project.observations(traceId=trace)
        if not any(
            r["traceId"] == trace
            and r.get("traceName") == "Synthetic runner turn · " + role
            for r in rows
        ):
            raise ValueError("Awaiting submitted trace from " + role)


if __name__ == "__main__":
    for attempt in range(15):
        try:
            verify(Project(), sys.argv[1:])
            break
        except (KeyError, OSError, ValueError):
            if attempt == 14:
                raise
            time.sleep(2)
