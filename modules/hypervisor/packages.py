"""Resolve supplemental Debian packages in a separate disposable Kali factory."""
from pathlib import Path
import subprocess

from guest import STATE, seed, start, run, wait_guest, ssh

def prepare():
    dest=STATE/"cache/kali-tools.tar"
    if dest.is_file():
        return
    name="factory-tools"
    path=STATE/name
    path.mkdir(exist_ok=True)
    disk=path/"root.qcow2"
    if not disk.exists():
        run("qemu-img","create","-f","qcow2","-F","qcow2","-b",STATE/"factory-kali/base.qcow2",disk)
    start(name,disk,seed(name),32217,1500,2,build=True)
    wait_guest(32217)
    ssh(32217,"sudo bash -se",input=b"""
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
mkdir -p /var/tmp/stean-debs/partial
pkgs=(qemu-system-x86 busybox-static cpio freerdp3-x11 python3-bcrypt)
for pkg in k9s lazydocker; do
    if apt-cache show "$pkg" >/dev/null 2>&1; then pkgs+=("$pkg"); fi
done
apt-get -o Dir::Cache::archives=/var/tmp/stean-debs -o Acquire::Retries=3 --no-install-recommends --download-only install -y "${pkgs[@]}"
""")
    with dest.with_suffix(".partial").open("wb") as stream:
        ssh(32217,"sudo sh -c 'cd /var/tmp/stean-debs && tar cf - *.deb'",stdout=stream)
    dest.with_suffix(".partial").replace(dest)
    ssh(32217,"sudo shutdown -h +0")

if __name__=="__main__": prepare()
