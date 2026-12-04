"""Seed deterministic synthetic turns through the local Langfuse ingestion API."""

import base64
import json
from pathlib import Path
import urllib.request
from uuid import NAMESPACE_URL, uuid5
import time
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "telemetry"))
from emit import trace_payload

credentials = json.loads(Path("/home/operator/.config/stean/monitor.json").read_text())
auth = (
    "Basic "
    + base64.b64encode(
        (credentials["public"] + ":" + credentials["secret"]).encode()
    ).decode()
)


def request(path, payload=None):
    req = urllib.request.Request(
        credentials["origin"] + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": auth},
    )
    with urllib.request.urlopen(req, timeout=8) as response:
        return json.load(response)


def seed():
    for attempt in range(90):
        try:
            if request("/api/public/projects")["data"]:
                break
        except OSError:
            time.sleep(2)
    stamp = Path("/var/lib/stean/linked-sample-v2.timestamp")
    if not stamp.exists():
        with stamp.open("x") as stream:
            stream.write(str(time.time_ns()))
    for host in ("left", "right"):
        trace = uuid5(NAMESPACE_URL, "stean/linked-sample-v2/" + host).hex
        root = uuid5(NAMESPACE_URL, trace + "/turn").hex[:16]
        tool = uuid5(NAMESPACE_URL, trace + "/tool").hex[:16]
        data = trace_payload(
            host, trace, root, tool, "Isolated smoke " + host, int(stamp.read_text())
        )
        for attempt in range(30):
            try:
                result = request("/api/public/otel/v1/traces", data)
                break
            except OSError:
                if attempt == 29:
                    raise
                time.sleep(2)
        if int(result.get("partialSuccess", {}).get("rejectedSpans", 0)):
            raise RuntimeError("Langfuse rejected synthetic spans")


if __name__ == "__main__":
    seed()
