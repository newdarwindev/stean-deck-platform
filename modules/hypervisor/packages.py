"""Resolve supplemental Debian packages in a separate disposable Kali factory."""

import hashlib

from guest import STATE, seed, start, run, wait_guest, ssh

PACKAGES = "linux-image-amd64 qemu-system-x86 qemu-utils lvm2 thin-provisioning-tools busybox-static cpio freerdp3-x11 python3-bcrypt docker-cli uidmap slirp4netns fuse-overlayfs"


def prepare():
    dest = STATE / "cache/kali-tools.tar"
    digest = hashlib.sha256(PACKAGES.encode()).hexdigest()
    receipt = dest.with_suffix(".packages.sha256")
    if dest.is_file() and receipt.exists() and receipt.read_text() == digest:
        return
    name = "factory-tools-" + digest[:8]
    path = STATE / name
    path.mkdir(exist_ok=True)
    disk = path / "root.qcow2"
    if not disk.exists():
        run(
            "qemu-img",
            "create",
            "-f",
            "qcow2",
            "-F",
            "qcow2",
            "-b",
            STATE / "factory-kali/base.qcow2",
            disk,
        )
    start(name, disk, seed(name, port=32216), 32216, 1500, 2, build=True)
    wait_guest(32216, host_alias=name)
    ssh(
        32216,
        "sudo bash -se",
        host_alias=name,
        input=b"""
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
mkdir -p /var/tmp/stean-debs/partial
pkgs=(PACKAGES_TO_INSTALL)
for pkg in k9s lazydocker; do
    if apt-cache show "$pkg" >/dev/null 2>&1; then pkgs+=("$pkg"); fi
done
apt-get -o Dir::Cache::archives=/var/tmp/stean-debs -o Acquire::Retries=3 --no-install-recommends --download-only install -y "${pkgs[@]}"
""".replace(b"PACKAGES_TO_INSTALL", PACKAGES.encode()),
    )
    with dest.with_suffix(".partial").open("wb") as stream:
        ssh(
            32216,
            "sudo sh -c 'cd /var/tmp/stean-debs && tar cf - *.deb'",
            host_alias=name,
            stdout=stream,
        )
    dest.with_suffix(".partial").replace(dest)
    receipt.write_text(digest)
    ssh(32216, "sudo shutdown -h +0", host_alias=name)


if __name__ == "__main__":
    prepare()
