"""Wire isolated source collectors to the TLS-protected Langfuse trace endpoint."""

import base64
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules/hypervisor"))
from guest import PROFILE, STATE, ssh

sys.path.insert(0, str(ROOT / "modules/workloads"))
from addons import telemetry_annotation, telemetry_env
from install import installed_images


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
    credentials = {
        name: json.loads(
            ssh(
                left,
                f"sudo kubectl -n stean get secret {name} -o json",
                stdout=subprocess.PIPE,
            ).stdout
        )["data"]["authorization"]
        for name in ("otel-project", "otel-diagnostics")
    }
    start_ns = ssh(
        left,
        "sudo kubectl -n stean get cm stean-telemetry-policy -o jsonpath='{.data.start-ns}'",
        stdout=subprocess.PIPE,
    ).stdout.decode()
    conf = (ROOT / "modules/workloads/otel.yaml").read_text()
    image = "localhost/stean/codex-otel-collector:locked"
    image_id = json.loads((STATE / "image-ids.json").read_text())[image]
    for role in ("left", "right"):
        port = PROFILE["roles"][role]["ssh"]
        if role == "right" and installed_images(port).get(image) != image_id:
            with (STATE / "cache/codex-otel-collector.tar").open("rb") as stream:
                ssh(port, "sudo k3s ctr images import - >/dev/null", stdin=stream)
            if installed_images(port).get(image) != image_id:
                raise RuntimeError(
                    "Source collector image differs from the staged archive"
                )
        ns = "stean-sources"

        def resource(kind, name, api="v1", **fields):
            return dict(
                apiVersion=api,
                kind=kind,
                metadata={"namespace": ns, "name": name},
                **fields,
            )

        apply(port, {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": ns}})
        for name, authorization in credentials.items():
            apply(port, resource("Secret", name, data={"authorization": authorization}))
        apply(
            port,
            resource(
                "ConfigMap",
                "stean-telemetry-policy",
                data={"start-ns": start_ns},
            ),
        )
        apply(port, resource("ConfigMap", "stean-ca", data={"ca.crt": ca}))
        apply(port, resource("ConfigMap", "source", data={"collector.yaml": conf}))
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
            "image": image,
            "imagePullPolicy": "Never",
            "args": ["--config=/stean/collector.yaml"],
            "readinessProbe": {"tcpSocket": {"port": 4318}, "periodSeconds": 2},
            "env": telemetry_env("https://left:8443", "otel-project"),
            "volumeMounts": [
                {"name": "cfg", "mountPath": "/stean"},
                {"name": "ca", "mountPath": "/stean-ca"},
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
                {"name": "ca", "configMap": {"name": "stean-ca"}},
                {"name": "queue", "persistentVolumeClaim": {"claimName": "queue"}},
            ],
        }
        # The API defaults rollingUpdate on existing Deployments. Remove it
        # atomically with the strategy change so both pods cannot open the queue.
        ssh(
            port,
            """if [ "$(sudo kubectl -n stean-sources get deploy source --ignore-not-found -o jsonpath='{.spec.strategy.type}')" = RollingUpdate ]; then
    sudo kubectl -n stean-sources patch deploy source --type=merge -p '{"spec":{"strategy":{"type":"Recreate","rollingUpdate":null}}}'
fi""",
        )
        apply(
            port,
            resource(
                "Deployment",
                "source",
                "apps/v1",
                spec={
                    "replicas": 1,
                    "strategy": {"type": "Recreate"},
                    "selector": {"matchLabels": labels},
                    "template": {
                        "metadata": {
                            "labels": labels,
                            "annotations": {
                                **telemetry_annotation(conf + ca),
                                "stean.invalid/source-image": image_id,
                            },
                        },
                        "spec": pod,
                    },
                },
            ),
        )
        ssh(port, "sudo bash /opt/stean/modules/telemetry/source.sh")

    right = PROFILE["roles"]["right"]["ssh"]
    ssh(
        right,
        "sudo tee /usr/local/share/ca-certificates/stean-ca.crt >/dev/null "
        "&& sudo update-ca-certificates >/dev/null",
        input=ca.encode(),
    )
    authorization = base64.b64decode(credentials["otel-project"]).decode()
    scheme, token = authorization.split(" ", 1)
    if scheme != "Basic":
        raise ValueError("Langfuse Conversations credential must use Basic auth")
    public_key, secret_key = base64.b64decode(token).decode().split(":", 1)
    plugin_config = json.dumps(
        {
            "enabled": False,
            "base_url": "https://left:8443",
            "public_key": public_key,
            "secret_key": secret_key,
            "environment": "codex-cli-direct",
        }
    ).encode()
    for port in (left, right):
        ssh(
            port,
            "sudo bash /opt/stean/modules/telemetry/install-langfuse.sh",
            input=plugin_config,
        )
    command = "sudo python3 /opt/stean/modules/telemetry/usage.py "
    digests = {
        role: ssh(port, command + "digest", stdout=subprocess.PIPE)
        .stdout.decode()
        .strip()
        for role, port in (("left", left), ("right", right))
    }
    if digests["right"] == digests["left"]:
        # The first Kali release paired both devices to the left credential.
        # Keep the original for rollback. The CLI's device ID and history do not move.
        digests["right"] = (
            ssh(right, command + "separate", stdout=subprocess.PIPE)
            .stdout.decode()
            .strip()
        )
    ssh(left, command + "enroll", input=json.dumps(digests).encode())
    for role, port in (("left", left), ("right", right)):
        ssh(port, "sudo bash /opt/stean/modules/telemetry/install-usage.sh " + role)


if __name__ == "__main__":
    install()
