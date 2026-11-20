"""Render a private timestamped cluster report using read-only resource projections."""

from datetime import datetime, timezone
from html import escape
import os
from pathlib import Path
import subprocess
import time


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
        response = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        value = response.stdout or "Unavailable"
        sections.append("<h2>" + heading + "</h2><pre>" + escape(value) + "</pre>")
    target = dest / "report.html"
    tmp = target.with_suffix(".new")
    tmp.write_text(
        "<meta charset=utf-8><title>Cluster monitor</title><style>body{background:#101923;color:#edf3fc;font:16px sans-serif;padding:24px}h2{color:#67dfff}</style><h1>Cluster monitor</h1>"
        + datetime.now(timezone.utc).isoformat()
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
