"""Install distribution packages in a disposable networked image factory."""

import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import tarfile
import shutil
import time

from guest import MEDIA, ROOT, STATE, run, seed, ssh, start, wait_guest


def prepare(osname):
    cache = STATE / "cache"
    original = cache / MEDIA[osname]["sha256"]
    if osname == "ubuntu":
        return original
    base = cache / "kali-cloud.qcow2"
    if not base.exists():
        with tarfile.open(original, "r|xz") as archive:
            for member in archive:
                if member.isfile() and member.name.endswith((".raw", ".qcow2", ".img")):
                    temp = cache / "kali-unpacked"
                    with temp.open("wb") as output:
                        shutil.copyfileobj(
                            archive.extractfile(member), output, 4 * 1024 * 1024
                        )
                    run("qemu-img", "convert", "-O", "qcow2", temp, str(base) + ".tmp")
                    Path(str(base) + ".tmp").replace(base)
                    temp.unlink()
                    break
            else:
                raise ValueError("Cloud archive contains no disk")
    return base


def build(osname):
    name = "factory-" + osname
    path = STATE / name
    path.mkdir(parents=True, exist_ok=True)
    with (path / "build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ready = path / "ready"
        if ready.exists():
            return
        base = prepare(osname)
        disk = path / "base.qcow2"
        if not disk.exists():
            run(
                "qemu-img",
                "create",
                "-f",
                "qcow2",
                "-F",
                "qcow2",
                "-b",
                base,
                disk,
                "32G" if osname == "kali" else "16G",
            )
        port = 32218 if osname == "ubuntu" else 32219
        start(name, disk, seed(name, port=port), port, 2048, 2, build=True)
        wait_guest(port)
        installer = ROOT / "modules/desktop" / (osname + "-packages.sh")
        with installer.open("rb") as source:
            ssh(port, "sudo bash -se", stdin=source)
        ssh(port, "sudo cloud-init clean --logs --machine-id && sudo shutdown -h +0")
        for _ in range(120):
            if subprocess.run(
                ["systemctl", "--user", "is-active", "--quiet", "sdp-" + name]
            ).returncode:
                ready.touch()
                return
            time.sleep(1)
        raise TimeoutError("Factory did not shut down")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("distribution", choices=["ubuntu", "kali"])
    build(parser.parse_args().distribution)
