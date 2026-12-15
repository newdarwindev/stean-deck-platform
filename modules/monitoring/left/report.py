"""Render a private timestamped cluster report using read-only resource projections."""

from datetime import datetime, timezone
from html import escape
import os
import json
from pathlib import Path
import subprocess
import time
from pages import page
from native_ui import package


def pods():
    status = package("live_status")
    config = {"cluster": {"context": "local"}, "overview": {"namespace": "stean"}}
    rows = status.pod_rows(status.kube_json(config, "pods"))
    return (
        "\n".join(
            f"{row['name']}   {row['ready']}/{row['desired']}   {row['reason']}   ↺{row['restarts']}"
            for row in rows
        )
        or "No pods"
    )


def collect():
    dest = Path.home() / ".local/state/stean"
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    sections = []
    for heading, resource in [
        ("Nodes", "nodes"),
        ("Controllers", "deploy,sts"),
        ("Pods", "pods"),
        ("Cluster services", "svc,endpointslices"),
        ("Volume claims", "pvc"),
    ]:
        cmd = ["kubectl", "--request-timeout=5s", "get", resource]
        if heading != "Nodes":
            cmd.extend(["-n", "stean"])
        try:
            value = (
                pods()
                if resource == "pods"
                else subprocess.check_output(
                    cmd, stderr=subprocess.DEVNULL, text=True, timeout=8
                )
            )
        except (
            OSError,
            ValueError,
            KeyError,
            RuntimeError,
            subprocess.SubprocessError,
        ):
            value = "Unavailable"

        sections.append("<h2>" + heading + "</h2><pre>" + escape(value) + "</pre>")
    try:
        data = json.loads(Path("/var/lib/stean-health/health.json").read_text())
        stamp = datetime.fromisoformat(data["checked"])
        stale = (datetime.now(timezone.utc) - stamp).total_seconds() > 120
        title = "Last sample · STALE" if stale else "Sample"

        def section(name, value):
            sections.insert(0, "<h2>" + name + "</h2><pre>" + escape(value) + "</pre>")

        for key, label in (
            ("volume", "SeaweedFS volume"),
            ("oom", "Retained SeaweedFS OOM incidents"),
            ("ingestionQueue", "Ingestion exporter"),
            ("sourceQueue", "Source exporter"),
        ):
            value = data.get(key)
            if value == []:
                content = "No recorded incidents"
            elif key.endswith("Queue") and isinstance(value, dict):
                labels = []
                for project, sample in (
                    ("Conversations", value),
                    ("Diagnostics", value.get("diagnostics") or {}),
                ):
                    pct = sample.get("percent")
                    occupancy = f"{pct:.2f}%" if pct is not None else "Unavailable"
                    status = " · occupancy warning" if sample.get("warning") else ""
                    sent = sample.get("sent")
                    labels.append(
                        f"{project}   {occupancy}{status}   ·   sent {sent if sent is not None else 'unknown'}"
                    )
                content = "\n".join(labels)
            elif isinstance(value, dict):
                content = "\n".join(
                    f"{field}   {reading if reading is not None else 'Unknown'}"
                    for field, reading in value.items()
                )
            else:
                content = (
                    json.dumps(value, indent=2) if value is not None else "Unknown"
                )
            section(label, content)
        activity = Path("/var/lib/stean-health/public/overview.html")
        if activity.is_file():
            sections.append(
                "<p><a href='https://localhost:8444/deck/overview.html'>Project activity and device usage</a></p>"
            )
        for sample in ("ingestionQueue", "sourceQueue"):
            if (data.get(sample) or {}).get("warning"):
                section(
                    "Queue occupancy warning",
                    f"{sample} is at {data[sample]['percent']:.1f}% of capacity",
                )
        section(
            "Cluster and object storage",
            f"{title}   {data['checked']}\nCluster   {data['cluster']}\nS3   {data.get('s3') or 'Unknown'}",
        )
    except (OSError, ValueError, KeyError):
        sections.insert(
            0, "<h2>Storage and telemetry</h2><p>Unknown · awaiting health sample</p>"
        )
    target = dest / "report.html"
    tmp = target.with_suffix(".new")
    tmp.write_text(
        page(
            "Cluster monitor", "Cluster monitor", "Stean Deck   /   Left", refresh=True
        )
        + "<p><a href='home.html'>Deck home</a> · <a href='https://localhost:8444/deck/overview.html'>Usage and inventory</a></p>"
        + "<p>Updated "
        + datetime.now(timezone.utc).strftime("%Y-%m-%d · %H:%M:%S UTC")
        + "</p>"
        + "".join(sections)
    )
    tmp.replace(target)


if __name__ == "__main__":
    os.umask(0o077)
    while True:
        try:
            collect()
        except (OSError, subprocess.SubprocessError):
            pass
        time.sleep(30)
