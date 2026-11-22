"""Publish a filtered, read-only view of the isolated cluster."""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import subprocess
import time

from smart import status
from storage import CLAIMS, STATE, json_command, publish, read

OUTPUT = Path("/run/stean-health/report.json")
QUANTITY = re.compile(r"\d+(?:\.\d+)?(?:[kKMGTPE]i?|[mun])?")


def kubectl(*args):
    return json_command(
        "runuser",
        "-u",
        "operator",
        "--",
        "env",
        "K3S_CONFIG_FILE=/dev/null",
        "KUBECONFIG=/home/operator/.kube/config",
        "kubectl",
        "--request-timeout=5s",
        "get",
        *args,
        "-o",
        "json",
    )["items"]


def project(obj):
    name = obj["metadata"]["name"]
    fields = obj.get("status", {})
    ready = next(
        (
            item.get("status") == "True"
            for item in fields.get("conditions", [])
            if item.get("type") == "Ready"
        ),
        None,
    )
    return {"name": name, "phase": fields.get("phase"), "ready": ready}


def claim(obj, volumes, location):
    requested = (
        obj.get("spec", {}).get("resources", {}).get("requests", {}).get("storage")
    )
    volume = obj.get("spec", {}).get("volumeName")
    path = volumes.get(volume)
    measured = None
    if path:
        candidate = Path(path).resolve()
        if candidate.parent == location.resolve() and candidate.is_dir():
            try:
                measured = int(
                    subprocess.check_output(
                        ("du", "-sx", "--block-size=1", "--", str(candidate)),
                        text=True,
                        timeout=6,
                    ).split()[0]
                )
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    return {
        "name": obj["metadata"]["name"],
        "phase": obj.get("status", {}).get("phase"),
        "requestedStorage": requested
        if requested and QUANTITY.fullmatch(requested)
        else None,
        "measuredUsedBytes": measured,
    }


def collect():
    storage = read(STATE / "storage.json", {})
    smart = status(read(STATE / "smart.json", {}), time.time())
    report = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "storage": storage,
        "smart": smart,
        "cluster": {},
    }
    for key, command in {
        "nodes": ("nodes",),
        "pods": ("pods", "-n", "stean"),
        "controllers": ("deployments,statefulsets", "-n", "stean"),
    }.items():
        try:
            report["cluster"][key] = [project(obj) for obj in kubectl(*command)]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            report["cluster"][key] = None
    try:
        volumes = {
            obj["metadata"]["name"]: obj.get("spec", {}).get("hostPath", {}).get("path")
            for obj in kubectl("pv")
        }
        report["cluster"]["claims"] = [
            claim(obj, volumes, CLAIMS) for obj in kubectl("pvc", "-n", "stean")
        ]
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        report["cluster"]["claims"] = None
    return report


if __name__ == "__main__":
    os.umask(0o027)
    publish(OUTPUT, collect())
