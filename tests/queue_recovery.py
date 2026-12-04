"""Exercise a reversible exporter outage against the isolated left deployment."""

import json
import subprocess
import sys
import time
from urllib.request import Request, urlopen
import uuid

sys.path[:0] = [
    "/opt/stean/modules/monitoring/left",
    "/opt/stean/modules/telemetry",
    "/opt/stean/modules/monitoring",
]
from health import queue, kube
from emit import trace_payload
from observations_api import Project


def kubectl(*args):
    subprocess.run(["kubectl", "-n", "stean", *args], check=True, timeout=150)


def wait(fn, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if result := fn():
                return result
        except (
            OSError,
            ValueError,
            KeyError,
            StopIteration,
            subprocess.SubprocessError,
        ):
            pass
        time.sleep(1)
    raise TimeoutError("Timed out waiting for " + fn.__name__)


def check():
    dep = "codex-otel-collector"
    svc = "langfuse-web"
    path = "/spec/selector/stean.invalid~1queue-test"
    tag = uuid.uuid4().hex
    if "stean.invalid/queue-test" in kube("get", "svc", svc)["spec"]["selector"]:
        raise ValueError("An exporter outage test is already in progress")
    project = Project()
    project.verify()
    testids = []

    def sample():
        return queue("stean", dep)

    assert sample()["capacityBytes"] == 64 * 1024**2
    selector = [dict(op="add", path=path, value=tag)]
    kubectl("patch", "svc", svc, "--type=json", "-p", json.dumps(selector))
    try:
        for _ in range(30):
            trace = uuid.uuid4().hex
            turn, tool = [uuid.uuid4().hex[:16] for _ in range(2)]
            data = trace_payload(
                "queue", trace, turn, tool, "Exporter outage fixture", time.time_ns()
            )
            with urlopen(
                Request(
                    "http://localhost:17444/v1/traces",
                    data=json.dumps(data).encode(),
                    headers={"Content-Type": "application/json"},
                ),
                timeout=4,
            ) as r:
                assert r.status == 200
            testids.append(trace)
            time.sleep(0.3)
        backlog = wait(lambda: sample()["bytes"])
        print("Before restart", backlog, "bytes", flush=True)
        kubectl("rollout", "restart", "deploy/" + dep)
        kubectl("rollout", "status", "deploy/" + dep, "--timeout=120s")
        retained = wait(lambda: sample()["bytes"])
        assert retained >= backlog, (backlog, retained)
        print("After restart", retained, "bytes", flush=True)
    finally:
        kubectl(
            "patch",
            "svc",
            svc,
            "--type=json",
            "-p",
            json.dumps(
                [dict(op="test", path=path, value=tag), dict(op="remove", path=path)]
            ),
        )
    wait(lambda: sample()["bytes"] == 0, 120)

    def readback():
        # Up to 60 observations per page; read each submitted trace by identity.
        return all(len(project.observations(traceId=t)) == 3 for t in testids)

    wait(readback, 150)
    print("Drained · all", len(testids), "submitted traces verified")


if __name__ == "__main__":
    check()
