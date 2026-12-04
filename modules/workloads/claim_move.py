"""Verified retained-claim cutover on the single-node left cluster."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring/left"))
from health import kube, pvc_path, object_digest

ROOT = Path("/var/lib/stean/claim-moves")
S3 = "langfuse-s3-all-in-one"
WRITERS = ("langfuse-worker", "langfuse-web")


def command(*args, data=None):
    return subprocess.check_output(
        ["kubectl", "-n", "stean", *args], input=data, timeout=150
    )


def put(obj):
    command("create", "-f", "-", data=json.dumps(obj).encode())


def store(path, data):
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


def inventory(directory):
    """Hash paths, modes, ownership, links, xattrs, and every regular file byte."""
    digest = hashlib.sha256()
    inodes = {}
    files = 0
    for path in [directory, *sorted(directory.rglob("*"))]:
        st = path.lstat()
        name = str(path.relative_to(directory))
        attrs = {
            k: os.getxattr(path, k, follow_symlinks=False).hex()
            for k in sorted(os.listxattr(path, follow_symlinks=False))
        }
        content = None
        if stat.S_ISREG(st.st_mode):
            inode = (st.st_dev, st.st_ino)
            if inode in inodes:
                content = ["hardlink", inodes[inode]]
            else:
                with path.open("rb") as stream:
                    content = hashlib.file_digest(stream, "sha256").hexdigest()
                inodes[inode] = name
            files += 1
        elif stat.S_ISLNK(st.st_mode):
            content = os.readlink(path)
        elif not stat.S_ISDIR(st.st_mode):
            raise ValueError("Unsupported volume entry " + name)
        digest.update(
            json.dumps(
                [name, st.st_mode, st.st_uid, st.st_gid, attrs, content]
            ).encode()
            + b"\n"
        )
    return dict(entries=files, sha256=digest.hexdigest())


def claim(deploy):
    vols = deploy["spec"]["template"]["spec"]["volumes"]
    return next(
        v["persistentVolumeClaim"]["claimName"] for v in vols if v["name"] == "data"
    )


def scale(name, replicas):
    command("scale", "deployment/" + name, "--replicas=" + str(replicas))
    if replicas:
        command("rollout", "status", "deployment/" + name, "--timeout=120s")
    else:
        labels = kube("get", "deploy", name)["spec"]["selector"]["matchLabels"]
        selector = ",".join(f"{k}={v}" for k, v in labels.items())
        if kube("get", "pod", "-l", selector)["items"]:
            command("wait", "--for=delete", "pod", "-l", selector, "--timeout=120s")


def ensure_target(s):
    labels = {"stean.invalid/migration": s["allocationID"]}
    name = s["target"]
    if not command("get", "pvc", name, "--ignore-not-found", "-o", "name").strip():
        if s.get("targetUID"):
            raise ValueError("Pinned destination claim disappeared")
        put(
            dict(
                apiVersion="v1",
                kind="PersistentVolumeClaim",
                metadata=dict(name=name, labels=labels),
                spec=dict(
                    storageClassName="stean-retain",
                    accessModes=["ReadWriteOnce"],
                    resources=dict(requests=dict(storage=s["size"])),
                ),
            )
        )
    pvc = kube("get", "pvc", name)
    if s.get("targetUID", pvc["metadata"]["uid"]) != pvc["metadata"]["uid"]:
        raise ValueError("Destination claim identity changed")
    if (
        pvc["metadata"].get("labels") != labels
        or pvc["spec"]["resources"]["requests"]["storage"] != s["size"]
    ):
        raise ValueError("Destination claim already belongs to another allocation")
    if pvc["status"]["phase"] != "Bound":
        binder = name + "-bind"
        if not command(
            "get", "pod", binder, "--ignore-not-found", "-o", "name"
        ).strip():
            put(
                dict(
                    apiVersion="v1",
                    kind="Pod",
                    metadata=dict(name=binder, labels=labels),
                    spec=dict(
                        automountServiceAccountToken=False,
                        restartPolicy="Never",
                        volumes=[
                            dict(
                                name="data",
                                persistentVolumeClaim=dict(
                                    claimName=name, readOnly=True
                                ),
                            )
                        ],
                        containers=[
                            dict(
                                name="bind",
                                image="localhost/stean/langfuse-s3-all-in-one:locked",
                                imagePullPolicy="Never",
                                command=["/bin/true"],
                                volumeMounts=[
                                    dict(name="data", mountPath="/claim", readOnly=True)
                                ],
                            )
                        ],
                    ),
                )
            )
        command(
            "wait",
            "--for=jsonpath={.status.phase}=Bound",
            "pvc/" + name,
            "--timeout=90s",
        )
        command(
            "wait",
            "--for=jsonpath={.status.phase}=Succeeded",
            "pod/" + binder,
            "--timeout=90s",
        )
    return pvc_path(name)


def switch(s, to):
    deploy = kube("get", "deploy", s["deployment"])
    current = claim(deploy)
    if current == to:
        return
    if current not in (s["source"], s["target"]):
        raise ValueError("Deployment claim changed")
    vol = next(
        i
        for i, v in enumerate(deploy["spec"]["template"]["spec"]["volumes"])
        if v["name"] == "data"
    )
    path = f"/spec/template/spec/volumes/{vol}/persistentVolumeClaim/claimName"
    command(
        "patch",
        "deployment/" + s["deployment"],
        "--type=json",
        "-p",
        json.dumps(
            [
                {"op": "test", "path": path, "value": current},
                {"op": "replace", "path": path, "value": to},
            ]
        ),
    )


def move(args):
    ROOT.mkdir(parents=True, exist_ok=True)
    path = ROOT / (args.deployment + ".json")
    if args.action == "prepare" and not path.exists():
        allocation = json.load(sys.stdin)
        deploy = kube("get", "deploy", args.deployment)
        source = claim(deploy)
        if source == args.target:
            raise ValueError("Source and destination are identical")
        src = pvc_path(source)
        used = int(subprocess.check_output(["du", "-s", "-B1", src]).split()[0])
        if args.deployment == S3:
            if (used + allocation["plannedImportBytes"]) < 0.75 * 10 * 1024**3:
                raise ValueError("Below the 75% migration trigger")
            if args.size != "50Gi":
                raise ValueError("Expected 50 GiB target")
            object_digest(write=True)
        if used + allocation["plannedImportBytes"] > allocation["estimatedGrowthBytes"]:
            raise ValueError("Physical allocation estimate is insufficient")
        if shutil.disk_usage(src).free < allocation["estimatedGrowthBytes"]:
            raise ValueError("Insufficient shared guest free space")
        names = (WRITERS if args.deployment == S3 else ()) + (args.deployment,)
        s = dict(
            deployment=args.deployment,
            source=source,
            target=args.target,
            size=args.size,
            sourceUID=kube("get", "pvc", source)["metadata"]["uid"],
            rollback=str(src),
            replicas={n: kube("get", "deploy", n)["spec"]["replicas"] for n in names},
            allocation=allocation,
            allocationID=uuid.uuid4().hex,
            phase="planned",
        )
        store(path, s)
    else:
        s = json.loads(path.read_text())
    if s["phase"] in ("resumed", "rolled-back"):
        raise ValueError("Migration is closed")
    if kube("get", "pvc", s["source"])["metadata"]["uid"] != s["sourceUID"]:
        raise ValueError("Original claim identity changed")
    src = pvc_path(s["source"])
    if args.action == "prepare":
        if s["phase"] != "planned" or (s["target"], s["size"]) != (
            args.target,
            args.size,
        ):
            raise ValueError("Different migration already recorded")
        ensure_target(s)
        s["targetUID"] = kube("get", "pvc", s["target"])["metadata"]["uid"]
        store(path, s)
        return
    if args.action == "rollback":
        if s["phase"] == "resuming":
            raise ValueError("Writers may have resumed")
        if s.get("inventory") and inventory(src) != s["inventory"]:
            raise ValueError("Rollback inventory changed")
        if s["phase"] != "planned":
            scale(s["deployment"], 0)
            switch(s, s["source"])
            for name, count in reversed(s["replicas"].items()):
                scale(name, count)
        s["phase"] = "rolled-back"
        store(path, s)
        return
    if not s.get("targetUID"):
        raise ValueError("Finish preparing the destination claim")
    dst = ensure_target(s)
    if args.action == "copy":
        if s["phase"] not in ("planned", "quiescing", "copying", "copied"):
            raise ValueError(s["phase"])
        if s["phase"] == "planned":
            if any(dst.iterdir()):
                raise ValueError("Destination is not empty")
            s["phase"] = "quiescing"
            store(path, s)
        for name in s["replicas"]:
            scale(name, 0)
        for pod in kube("get", "pods")["items"]:
            if pod["status"]["phase"] not in ("Succeeded", "Failed") and any(
                v.get("persistentVolumeClaim", {}).get("claimName")
                in (s["source"], s["target"])
                for v in pod["spec"].get("volumes", [])
            ):
                raise ValueError("A pod still mounts a migration claim")
        source_inventory = inventory(src)
        if s.get("inventory", source_inventory) != source_inventory:
            raise ValueError("Original inventory changed during the interrupted copy")
        s.update(phase="copying", inventory=source_inventory)
        store(path, s)
        subprocess.run(
            ["cp", "-a", "--sparse=always", str(src) + "/.", dst], check=True
        )
        if inventory(src) != s["inventory"] or inventory(dst) != s["inventory"]:
            raise ValueError("Incomplete copy")
        s["phase"] = "copied"
    elif args.action == "cutover":
        if s["phase"] not in ("copied", "switching"):
            raise ValueError(s["phase"])
        if s["phase"] == "copied" and (
            inventory(src) != s["inventory"] or inventory(dst) != s["inventory"]
        ):
            raise ValueError("Verified inventory changed")
        s["phase"] = "switching"
        store(path, s)
        switch(s, s["target"])
        scale(s["deployment"], s["replicas"][s["deployment"]])
        if s["deployment"] == S3:
            object_digest()
        else:
            if inventory(dst) != s["inventory"]:
                raise ValueError("Readback failed")
        s["phase"] = "verified"
    elif args.action == "resume":
        if s["phase"] not in ("verified", "resuming"):
            raise ValueError(s["phase"])
        s["phase"] = "resuming"
        store(path, s)
        for name, count in reversed(s["replicas"].items()):
            if name != s["deployment"]:
                scale(name, count)
        s["phase"] = "resumed"
    store(path, s)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "action", choices=("prepare", "copy", "cutover", "rollback", "resume")
    )
    ap.add_argument("deployment")
    ap.add_argument("--target")
    ap.add_argument("--size")
    args = ap.parse_args()
    import re

    for name in [args.deployment] + ([args.target] if args.action == "prepare" else []):
        if not name or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,48}", name):
            ap.error("Invalid resource name")
    with open("/run/stean-claim-move.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        move(args)
