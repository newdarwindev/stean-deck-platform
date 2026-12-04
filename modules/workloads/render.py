"""Prepare deterministic, namespace-scoped Helm resources and offline operator inputs."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import yaml
from addons import attach_tls, extras

ROOT = Path(__file__).resolve().parent
NS = "stean"


def documents(path):
    return [obj for obj in yaml.safe_load_all(path.read_text()) if obj]


def write(dest, docs):
    dest.write_text(
        json.dumps(
            {"apiVersion": "v1", "kind": "List", "items": docs}, separators=(",", ":")
        )
    )


def image_mapping():
    images = {
        **json.loads((ROOT / "images.json").read_text()),
        **json.loads((ROOT / "operators.json").read_text()),
    }
    return {
        ref.split("@")[0].split("/")[-1].split(":")[0]: "localhost/stean/"
        + role
        + ":locked"
        for role, ref in images.items()
    }


def alias(ref):
    if "@" in ref:
        for role, source in json.loads((ROOT / "images.json").read_text()).items():
            if ref.split("@")[1] == source.split("@")[1]:
                return "localhost/stean/" + role + ":locked"
    return image_mapping()[ref.split("@")[0].split("/")[-1].split(":")[0]]


def pod_images(pod):
    for c in pod.get("initContainers", []) + pod["containers"]:
        c["image"] = alias(c["image"])
        c["imagePullPolicy"] = "Never"


def chart(obj):
    kind = obj["kind"]
    name = obj["metadata"]["name"]
    if kind == "Secret":
        if name not in {"langfuse-app", "langfuse-s3-sftp-secret"}:
            raise ValueError(name)
        return None
    obj["metadata"]["namespace"] = NS
    spec = obj.get("spec", {})
    if kind in {"Deployment", "StatefulSet", "Job"}:
        pod = spec["template"]["spec"]
        pod["automountServiceAccountToken"] = False
        pod_images(pod)
        for c in pod["containers"]:
            c["resources"] = {
                "requests": {"memory": "128Mi", "cpu": "75m"},
                "limits": {"memory": "512Mi"},
            }
            if name == "langfuse-s3-all-in-one" and c["name"] == "seaweedfs":
                c["resources"]["requests"]["memory"] = "768Mi"
                c["resources"]["limits"]["memory"] = "1Gi"
                c["env"] = [e for e in c.get("env", []) if e["name"] != "GOMEMLIMIT"]
                c["env"].append({"name": "GOMEMLIMIT", "value": "800MiB"})
            if name.startswith("langfuse-") and name in (
                "langfuse-web",
                "langfuse-worker",
            ):
                c["resources"] = {
                    "requests": {"memory": "512Mi", "cpu": "150m"},
                    "limits": {"memory": "1536Mi"},
                }
                c["env"] = [
                    e
                    for e in c.get("env", [])
                    if not e["name"].startswith("LANGFUSE_S3_MEDIA_UPLOAD")
                ]
                c["env"].append(
                    {"name": "NODE_OPTIONS", "value": "--max-old-space-size=1152"}
                )
                if "livenessProbe" in c:
                    c["startupProbe"] = {**c["livenessProbe"], "failureThreshold": 90}
            if name == "langfuse-web":
                for key in [
                    "ORG_ID",
                    "ORG_NAME",
                    "PROJECT_ID",
                    "PROJECT_NAME",
                    "PROJECT_PUBLIC_KEY",
                    "PROJECT_SECRET_KEY",
                    "USER_EMAIL",
                    "USER_NAME",
                    "USER_PASSWORD",
                ]:
                    c["env"].append(
                        {
                            "name": "LANGFUSE_INIT_" + key,
                            "valueFrom": {
                                "secretKeyRef": {"name": "stean-project", "key": key}
                            },
                        }
                    )
            if name == "homarr-workload":
                c["env"] = [
                    e
                    for e in c.get("env", [])
                    if e["name"] not in {"NO_EXTERNAL_CONNECTION", "NEXTAUTH_URL"}
                ]
                c.setdefault("env", []).extend(
                    [
                        {"name": "NO_EXTERNAL_CONNECTION", "value": "true"},
                        {"name": "NEXTAUTH_URL", "value": "https://localhost:8444"},
                    ]
                )
    if kind in {"ClickHouseCluster", "KeeperCluster"}:
        c = spec["containerTemplate"]
        local = alias(c["image"]["repository"])
        c["image"] = {"repository": local.rsplit(":", 1)[0], "tag": "locked"}
        limit = "1800Mi" if kind == "ClickHouseCluster" else "512Mi"
        c["resources"] = {
            "requests": {"memory": "256Mi", "cpu": "150m"},
            "limits": {"memory": limit},
        }
    return obj


def render(media, out):
    out.mkdir(parents=True, exist_ok=True)
    sources = json.loads((ROOT / "charts/sources.json").read_text())
    for name, source in sources.items():
        file = media / name
        if not file.exists():
            subprocess.run(
                ["curl", "-fsSL", "--retry", "3", source["url"], "-o", str(file)],
                check=True,
            )
        if hashlib.sha256(file.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError(f"Unexpected {name} digest")
        if name in {"cert-manager", "clickhouse-operator"}:
            docs = documents(file)
            for obj in docs:
                if obj["kind"] == "Deployment":
                    pod_images(obj["spec"]["template"]["spec"])
        else:
            raw = subprocess.check_output(
                [
                    "helm",
                    "template",
                    name,
                    str(file),
                    "-n",
                    NS,
                    "--kube-version",
                    "1.36.5",
                    "--api-versions",
                    "clickhouse.com/v1alpha1/ClickHouseCluster",
                    "--api-versions",
                    "clickhouse.com/v1alpha1/KeeperCluster",
                    "--skip-tests",
                    "-f",
                    str(ROOT / "charts" / (name + ".yaml")),
                ]
            )
            docs = [
                r
                for obj in yaml.safe_load_all(raw)
                if obj and (r := chart(obj)) is not None
            ]
        for doc in list(docs):
            if doc["kind"] == "Deployment" and doc["metadata"]["name"] in {
                "langfuse-web",
                "homarr-workload",
            }:
                docs.extend(attach_tls(doc))
        write(out / (name + ".json"), docs)
    write(out / "addons.json", extras())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    render(args.cache, args.output)
