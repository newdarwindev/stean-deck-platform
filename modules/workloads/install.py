"""Load local media through SSH, then reconcile the two independent K3s nodes."""

import argparse
import json
import hashlib
import tarfile
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import ROOT, PROFILE, STATE, ssh

MEDIA = json.loads((ROOT / "platform/k3s-media.json").read_text())
CACHE = STATE / "cache"


def transfer(role, source, target):
    with source.open("rb") as stream:
        ssh(
            PROFILE["roles"][role]["ssh"],
            "sudo sh -ec 'umask 077; cat > "
            + target
            + ".new && mv "
            + target
            + ".new "
            + target
            + "'",
            stdin=stream,
        )


def init(role):
    port = PROFILE["roles"][role]["ssh"]
    for name, dest in [
        ("k3s", "/usr/local/bin/k3s"),
        (
            "k3s-airgap-images-amd64.tar.zst",
            "/var/lib/rancher/k3s/agent/images/airgap.tar.zst",
        ),
    ]:
        digest = MEDIA[name]["sha256"]
        ssh(port, "sudo mkdir -p " + str(Path(dest).parent))
        check = ssh(
            port,
            "sudo sha256sum " + dest + " 2>/dev/null || true",
            stdout=subprocess.PIPE,
        ).stdout.decode()
        if check.split(" ")[0] != digest:
            transfer(role, CACHE / digest, dest)
            ssh(port, "echo '" + digest + "  " + dest + "' | sudo sha256sum -c -")
    ssh(
        port,
        "sudo chmod 755 /usr/local/bin/k3s; sudo bash /opt/stean/modules/workloads/node.sh "
        + role,
    )


def archive_id(path, tag):
    with tarfile.open(path, "r:") as archive:
        entries = json.load(archive.extractfile("manifest.json"))
        configs = [
            entry["Config"] for entry in entries if tag in entry.get("RepoTags", [])
        ]
        if len(configs) != 1:
            raise ValueError(f"Expected one image named {tag} in {path.name}")
        config = archive.extractfile(configs[0]).read()
    return "sha256:" + hashlib.sha256(config).hexdigest()


def installed_images(port):
    data = ssh(port, "sudo k3s crictl images -o json", stdout=subprocess.PIPE).stdout
    return {
        tag: image["id"]
        for image in json.loads(data)["images"]
        for tag in image.get("repoTags", [])
    }


def load_images(available=False):
    port = PROFILE["roles"]["left"]["ssh"]
    names = [
        *json.loads((ROOT / "modules/workloads/images.json").read_text()),
        *json.loads((ROOT / "modules/workloads/operators.json").read_text()),
        "tokscale-hub",
    ]
    present = installed_images(port)
    expected = {}
    for name in names:
        tag = f"localhost/stean/{name}:locked"
        archive = CACHE / (name + ".tar")
        if available and not archive.is_file():
            continue
        expected[tag] = archive_id(archive, tag)
        if present.get(tag) == expected[tag]:
            continue
        print(f"Import {name}", flush=True)
        with archive.open("rb") as stream:
            ssh(port, "sudo k3s ctr images import - >/dev/null", stdin=stream)
    installed = installed_images(port)
    if any(installed.get(tag) != expected_id for tag, expected_id in expected.items()):
        raise RuntimeError("Imported image differs from the staged archive")
    if not available:
        tmp = STATE / "image-ids.new"
        tmp.write_text(json.dumps(expected, sort_keys=True))
        tmp.replace(STATE / "image-ids.json")


def stamp_images(resources, images):
    for resource in resources["items"]:
        if resource["kind"] in {"Deployment", "StatefulSet", "DaemonSet"}:
            template = resource["spec"]["template"]
            spec = template["spec"]
            ids = [
                images[c["image"]]
                for c in spec.get("initContainers", []) + spec["containers"]
                if c["image"] in images
            ]
            if ids:
                signature = hashlib.sha256(" ".join(ids).encode()).hexdigest()
                metadata = template["metadata"]
                metadata["annotations"] = {
                    **(metadata.get("annotations") or {}),
                    "stean.invalid/image-set": signature,
                }


def apply():
    role = "left"
    port = PROFILE["roles"][role]["ssh"]
    manifests = STATE / "manifests"
    for name in ["cert-manager", "clickhouse-operator", "homarr", "langfuse", "addons"]:
        manifest = manifests / (name + ".json")
        resources = json.loads(manifest.read_text())
        images = json.loads((STATE / "image-ids.json").read_text())
        stamp_images(resources, images)
        destination = "/var/lib/stean/" + name + ".json"
        ssh(
            port,
            "sudo sh -ec 'umask 077; cat > "
            + destination
            + ".new && mv "
            + destination
            + ".new "
            + destination
            + "'",
            input=json.dumps(resources).encode(),
        )
    ssh(port, "sudo bash /opt/stean/modules/workloads/apply.sh")
    ssh(port, "sudo -Hu operator python3 /opt/stean/modules/workloads/seed.py")
    ssh(port, "sudo -Hu operator python3 /opt/stean/modules/telemetry/replay.py")
    ssh(port, "sudo python3 /opt/stean/modules/workloads/homarr.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["right", "left", "images", "available", "apply"]
    )
    action = parser.parse_args().action
    if action in {"images", "available"}:
        load_images(action == "available")
    elif action == "apply":
        apply()
    else:
        init(action)
