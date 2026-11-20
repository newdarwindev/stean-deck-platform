"""Wire isolated source collectors to the TLS-protected Langfuse trace endpoint."""

import base64
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules/hypervisor"))
from guest import PROFILE, STATE, ssh


def apply(port, resource):
    ssh(
        port,
        "sudo kubectl apply --server-side -f - >/dev/null",
        input=json.dumps(resource).encode(),
    )


def install():
    left = PROFILE["roles"]["left"]["ssh"]
    ca = ssh(
        left, "sudo cat /var/lib/stean/certs/ca.crt", stdout=subprocess.PIPE
    ).stdout.decode()
    project = json.loads(
        ssh(
            left,
            "sudo cat /home/operator/.config/stean/monitor.json",
            stdout=subprocess.PIPE,
        ).stdout
    )
    auth = base64.b64encode(
        (project["public"] + ":" + project["secret"]).encode()
    ).decode()
    for role in ["left", "right"]:
        port = PROFILE["roles"][role]["ssh"]
        if role == "right":
            with (STATE / "cache/codex-otel-collector.tar").open("rb") as stream:
                ssh(port, "sudo k3s ctr images import - >/dev/null", stdin=stream)
        ns = "stean-sources"

        def resource(kind, name, api="v1", **fields):
            return dict(
                apiVersion=api,
                kind=kind,
                metadata={"namespace": ns, "name": name},
                **fields,
            )

        apply(port, {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": ns}})
        apply(
            port,
            resource(
                "Secret",
                "tracing",
                data={
                    "authorization": base64.b64encode(
                        ("Basic " + auth).encode()
                    ).decode()
                },
            ),
        )
        conf = (
            (ROOT / "modules/workloads/otel.yaml")
            .read_text()
            .replace("http://langfuse-web:3000", "https://left:8443")
            .replace(
                "    sending_queue:",
                "    tls:\n      ca_file: /stean/ca.crt\n    sending_queue:",
            )
        )
        apply(
            port,
            resource(
                "ConfigMap", "source", data={"collector.yaml": conf, "ca.crt": ca}
            ),
        )
        apply(
            port,
            resource(
                "PersistentVolumeClaim",
                "queue",
                spec={
                    "accessModes": ["ReadWriteOnce"],
                    "storageClassName": "local-path",
                    "resources": {"requests": {"storage": "1Gi"}},
                },
            ),
        )
        labels = {"app": "source"}
        c = {
            "name": "collector",
            "image": "localhost/stean/codex-otel-collector:locked",
            "imagePullPolicy": "Never",
            "args": ["--config=/stean/collector.yaml"],
            "env": [
                {
                    "name": "AUTHORIZATION",
                    "valueFrom": {
                        "secretKeyRef": {"name": "tracing", "key": "authorization"}
                    },
                }
            ],
            "volumeMounts": [
                {"name": "cfg", "mountPath": "/stean"},
                {"name": "queue", "mountPath": "/queue"},
            ],
        }
        pod = {
            "serviceAccountName": "default",
            "automountServiceAccountToken": False,
            "containers": [c],
            "securityContext": {"fsGroup": 10001},
            "hostAliases": [
                {"ip": PROFILE["roles"]["left"]["ip"], "hostnames": ["left"]}
            ],
            "volumes": [
                {"name": "cfg", "configMap": {"name": "source"}},
                {"name": "queue", "persistentVolumeClaim": {"claimName": "queue"}},
            ],
        }
        apply(
            port,
            resource(
                "Deployment",
                "source",
                "apps/v1",
                spec={
                    "replicas": 1,
                    "selector": {"matchLabels": labels},
                    "template": {"metadata": {"labels": labels}, "spec": pod},
                },
            ),
        )
        ssh(port, "sudo bash /opt/stean/modules/telemetry/source.sh")

    ssh(left, "sudo bash /opt/stean/modules/telemetry/install-usage.sh")


if __name__ == "__main__":
    install()
