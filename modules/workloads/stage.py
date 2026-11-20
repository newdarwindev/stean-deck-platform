"""Fetch verified K3s media and platform-specific OCI images before guest boot."""

import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from fetch import CACHE, ROOT, fetch


def copy_image(item):
    role, ref = item
    target = CACHE / (role + ".tar")
    stamp = target.with_suffix(".source")
    if target.is_file() and stamp.exists() and stamp.read_text() == ref:
        return
    registry = ref.split("/")[0]
    qualified = (
        ref
        if "." in registry
        else "docker.io/" + ("library/" if "/" not in ref else "") + ref
    )
    # containers/image accepts one selector. The digest pins the image uniquely.
    repository, digest = qualified.split("@")
    if ":" in repository.rsplit("/", 1)[-1]:
        repository = repository.rsplit(":", 1)[0]
    tmp = target.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    subprocess.run(
        [
            "skopeo",
            "--override-os",
            "linux",
            "--override-arch",
            "amd64",
            "copy",
            "--retry-times",
            "4",
            "docker://" + repository + "@" + digest,
            "docker-archive:" + str(tmp) + ":localhost/stean/" + role + ":locked",
        ],
        check=True,
    )
    tmp.replace(target)
    stamp.write_text(ref)


if __name__ == "__main__":
    os.umask(0o077)
    CACHE.mkdir(parents=True, exist_ok=True)
    jobs = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for item in json.loads((ROOT / "platform/k3s-media.json").read_text()).items():
            jobs.append(pool.submit(fetch, item))
        images = {}
        for filename in ["images.json", "operators.json"]:
            images.update(
                json.loads((ROOT / "modules/workloads" / filename).read_text())
            )
        for item in images.items():
            jobs.append(pool.submit(copy_image, item))
        for job in jobs:
            job.result()
