"""Sample privileged lab health and publish only measurements to the desktop."""

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import quote
from urllib.request import urlopen
import xml.etree.ElementTree as ET

STATE = Path("/var/lib/stean-health")
ERRORS = (
    OSError,
    subprocess.SubprocessError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    ET.ParseError,
)


def kube(*args):
    return json.loads(
        subprocess.check_output(
            ["kubectl", "--request-timeout=5s", "-n", "stean", *args, "-o", "json"],
            timeout=8,
            stderr=subprocess.DEVNULL,
        )
    )


def signed_request(path, *, byte_range=False, body=None):
    secret = kube("get", "secret", "langfuse-s3-auth")["data"]
    key, password = (
        base64.b64decode(secret[k]).decode() for k in ("accessKey", "secretKey")
    )
    ip = kube("get", "svc", "langfuse-s3-all-in-one")["spec"]["clusterIP"]
    cmd = [
        "curl",
        "-fsS",
        "--max-time",
        "6",
        "--max-filesize",
        "1048576",
        "--aws-sigv4",
        "aws:amz:us-east-1:s3",
        "--config",
        "-",
        "http://" + ip + ":8333/langfuse-events/" + path,
    ]
    if byte_range:
        cmd += ["--range", "0-0"]
    if body is not None:
        cmd += ["--request", "PUT", "--data-binary", body]
    return subprocess.check_output(
        cmd,
        input=("user = " + json.dumps(key + ":" + password) + "\n").encode(),
        stderr=subprocess.DEVNULL,
        timeout=8,
    )


def s3_read():
    listing = ET.fromstring(signed_request("?list-type=2&max-keys=1&prefix=events%2F"))
    key = next(
        (n.text for n in listing.iter() if n.tag.rsplit("}", 1)[-1] == "Key"), None
    )
    if not key:
        return "No event found"
    value = signed_request(quote(key, safe="/"), byte_range=True)
    return "Verified signed object read" if len(value) == 1 else "Invalid ranged read"


def object_digest(write=False):
    value = "Stean Deck isolated storage probe v1\n"
    digest = hashlib.sha256(value.encode()).hexdigest()
    path = "qualification/" + digest
    if write:
        signed_request(path, body=value)
    if hashlib.sha256(signed_request(path)).hexdigest() != digest:
        raise ValueError("S3 readback digest mismatch")
    return digest


def metrics(text):
    result = {}
    for line in text.splitlines():
        m = re.fullmatch(
            r"(otelcol_exporter_[a-z_]+)(?:\{([^}]*)\})? ([0-9.eE+-]+)(?: \d+)?", line
        )
        if not m:
            continue
        labels = dict(re.findall(r'(\w+)="([^"]*)"', m[2] or ""))
        exporter = labels.get("exporter")
        if exporter:
            result.setdefault(exporter, {})[
                m[1].removeprefix("otelcol_exporter_").removesuffix("_total")
            ] = float(m[3])
    return result


def queue(ns, app):
    pods = kube("get", "pods", "-n", ns, "-l", "app=" + app)["items"]
    pod = next(
        p
        for p in pods
        if p.get("status", {}).get("phase") == "Running"
        and not p["metadata"].get("deletionTimestamp")
    )
    with urlopen("http://" + pod["status"]["podIP"] + ":8888/metrics", timeout=3) as f:
        exporters = metrics(f.read(2**20).decode())
    if not exporters:
        raise ValueError("Queue metrics missing")
    retries = None
    try:
        logs = subprocess.check_output(
            [
                "kubectl",
                "--request-timeout=4s",
                "-n",
                ns,
                "logs",
                pod["metadata"]["name"],
                "--since=5m",
                "--limit-bytes=1048576",
            ],
            text=True,
            timeout=6,
            stderr=subprocess.DEVNULL,
        )
        retries = sum(
            "will retry" in line.lower() or "will be retried" in line.lower()
            for line in logs.splitlines()
        )
    except ERRORS:
        pass
    conversations = queue_sample(exporters.get("otlphttp/langfuse", {}))
    conversations["diagnostics"] = queue_sample(
        exporters.get("otlphttp/diagnostics", {})
    )
    conversations["retryLogEntries5m"] = retries
    return conversations


def queue_sample(value):
    size, cap = value.get("queue_size"), value.get("queue_capacity")
    percent = 100 * size / cap if size is not None and cap else None
    return dict(
        bytes=size,
        capacityBytes=cap,
        percent=percent,
        warning=percent >= 70 if percent is not None else None,
        enqueueFailed=value.get("enqueue_failed_spans"),
        sendFailed=value.get("send_failed_spans"),
        sent=value.get("sent_spans"),
    )


def pvc_path(name):
    claim = kube("get", "pvc", name)
    pv = kube("get", "pv", claim["spec"]["volumeName"])
    if (
        pv["spec"]["claimRef"]["uid"] != claim["metadata"]["uid"]
        or pv["spec"]["persistentVolumeReclaimPolicy"] != "Retain"
    ):
        raise ValueError("Unexpected volume identity or retention")
    directory = Path(pv["spec"]["hostPath"]["path"]).resolve(strict=True)
    if directory.parent != Path("/var/lib/rancher/k3s/storage"):
        raise ValueError("Unexpected volume location")
    return directory


def volume():
    deployment = kube("get", "deploy", "langfuse-s3-all-in-one")
    name = next(
        v["persistentVolumeClaim"]["claimName"]
        for v in deployment["spec"]["template"]["spec"]["volumes"]
        if v["name"] == "data"
    )
    path = pvc_path(name)
    used = int(
        subprocess.check_output(["du", "-sx", "-B1", path], timeout=30).split()[0]
    )
    requested = kube("get", "pvc", name)["spec"]["resources"]["requests"]["storage"]
    return dict(
        claim=name,
        requested=requested,
        moveTo50GiDue=(used >= 10 * 1024**3 * 0.75) if requested == "10Gi" else False,
        usedBytes=used,
        sharedFreeBytes=shutil.disk_usage(path).free,
    )


def incidents():
    file = STATE / "seaweed-incidents.jsonl"
    previous = (
        [json.loads(l) for l in file.read_text().splitlines()] if file.exists() else []
    )
    seen = {r["key"] for r in previous}
    deployment = kube("get", "deploy", "langfuse-s3-all-in-one")
    selector = ",".join(
        f"{k}={v}" for k, v in deployment["spec"]["selector"]["matchLabels"].items()
    )
    for pod in kube("get", "pods", "-l", selector)["items"]:
        for c in pod["status"].get("containerStatuses", []):
            for state in ("state", "lastState"):
                term = c.get(state, {}).get("terminated", {})
                if term.get("reason") != "OOMKilled":
                    continue
                key = (
                    pod["metadata"]["uid"] + "/" + c["name"] + "/" + term["finishedAt"]
                )
                if key in seen:
                    continue
                row = dict(
                    key=key,
                    reason="OOMKilled",
                    at=term["finishedAt"],
                    pod=pod["metadata"]["name"],
                )
                with file.open("a") as stream:
                    stream.write(json.dumps(row) + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                previous.append(row)
                seen.add(key)
    return previous[-20:]


def status_code(path):
    try:
        with urlopen(
            "https://localhost:8443/api/public/" + path, timeout=3
        ) as response:
            return response.status
    except ERRORS:
        return None


def services(now):
    """The packaged monitor accepts a small, non-secret projection of pod health."""
    names = {
        "langfuse-web": "Web",
        "langfuse-worker": "Worker",
        "codex-otel-collector": "OTel",
    }
    workloads = []
    for d in kube("get", "deploy")["items"]:
        key = d["metadata"]["name"]
        if key in names:
            workloads.append(
                [
                    names[key],
                    None,
                    None,
                    d.get("status", {}).get("readyReplicas", 0),
                    d["spec"].get("replicas", 1),
                ]
            )
    containers = []
    events = []
    for pod in kube("get", "pods")["items"]:
        if pod.get("status", {}).get("phase") in ("Succeeded", "Failed") or pod[
            "metadata"
        ].get("deletionTimestamp"):
            continue
        for c in pod.get("status", {}).get("containerStatuses", []):
            name = names.get(c["name"], c["name"])
            containers.append([name, None, None, None, None, c.get("ready") is True])
            last = c.get("lastState", {}).get("terminated")
            if last:
                events.append(
                    [
                        name,
                        last.get("finishedAt", ""),
                        last.get("reason", "unknown"),
                        last.get("exitCode"),
                    ]
                )
    return dict(
        time=now,
        health=[None, status_code("health")],
        ready=[None, status_code("ready")],
        workloads=workloads,
        events=events,
        containers=containers,
    )


def collect():
    STATE.mkdir(mode=0o755, exist_ok=True)
    uid = kube("get", "namespace", "kube-system")["metadata"]["uid"]
    binding = STATE / "cluster.uid"
    if not binding.exists():
        with binding.open("x") as out:
            out.write(uid)
    if uid != binding.read_text() or os.uname().nodename != "left":
        raise ValueError("Unexpected cluster identity")
    target = STATE / "health.json"
    old = json.loads(target.read_text()) if target.exists() else {}
    data = dict(cluster=uid, checked=datetime.now(timezone.utc).isoformat())
    for name, fn in (
        ("s3", s3_read),
        ("volume", volume),
        ("oom", incidents),
        ("ingestionQueue", lambda: queue("stean", "codex-otel-collector")),
        ("sourceQueue", lambda: queue("stean-sources", "source")),
    ):
        try:
            data[name] = fn()
            if name.endswith("Queue"):
                previous = old.get(name) or {}
                for before, current in (
                    (previous, data[name]),
                    (previous.get("diagnostics") or {}, data[name]["diagnostics"]),
                ):
                    a, b = before.get("bytes"), current["bytes"]
                    current["drainedBytesSinceSample"] = (
                        max(0, a - b) if a is not None and b is not None else None
                    )
        except ERRORS + (StopIteration,):
            data[name] = None
    try:
        data["services"] = services(data["checked"])
        # Reachability is measured by the collector's own exporter metrics.
        data["services"]["collector"] = (
            "Server available" if data.get("ingestionQueue") else "Unavailable"
        )
    except ERRORS:
        data["services"] = None
    tmp = target.with_suffix(".new")
    tmp.write_text(json.dumps(data))
    tmp.chmod(0o644)
    tmp.replace(target)


if __name__ == "__main__":
    collect()
    from overview import publish

    publish(STATE / "public")
