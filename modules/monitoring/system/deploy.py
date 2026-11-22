"""Reconcile the private services and perform the one-time cold volume migration."""

import argparse
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hypervisor"))
from guest import PROFILE, ssh

MOUNT = "/var/lib/rancher/k3s/storage"
BOOT = "cat /proc/sys/kernel/random/boot_id"


def query(port, command):
    return ssh(port, command, stdout=subprocess.PIPE, timeout=8).stdout.decode().strip()


def provision_claim_volume():
    port = PROFILE["roles"]["left"]["ssh"]
    ssh(port, "sudo bash /opt/stean/modules/monitoring/system/install-claim-volume.sh")
    mounted = query(port, f"findmnt -n --mountpoint {MOUNT} -o SOURCE || true")
    if mounted == "/dev/mapper/stean_claims-storage":
        return
    if mounted:
        raise RuntimeError(f"Existing storage mount is owned by {mounted}")

    previous = query(port, BOOT)
    print("Rebooting left for an offline copy of its persistent volumes", flush=True)
    try:
        ssh(port, "sudo systemctl reboot --no-block", timeout=8)
    except subprocess.CalledProcessError as error:
        if error.returncode != 255:
            raise
    deadline = time.monotonic() + 260
    while time.monotonic() < deadline:
        try:
            boot = query(port, BOOT)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            boot = None
        if boot and boot != previous:
            break
        time.sleep(3)
    else:
        raise RuntimeError("Left has not returned from the storage migration reboot")
    ssh(
        port, "sudo systemctl start stean-claim-volume.service k3s.service", timeout=300
    )
    ssh(
        port,
        "sudo kubectl wait --for=condition=Ready node/left --timeout=180s",
        timeout=190,
    )
    if (
        query(port, f"findmnt -n --mountpoint {MOUNT} -o SOURCE")
        != "/dev/mapper/stean_claims-storage"
    ):
        raise RuntimeError(
            "The thin-provisioned volume is not mounted on the left node"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--claims", action="store_true")
    args = parser.parse_args()
    if args.claims:
        provision_claim_volume()
        return
    for role in ("left", "right"):
        ssh(
            PROFILE["roles"][role]["ssh"],
            "sudo bash /opt/stean/modules/monitoring/system/install.sh " + role,
        )


if __name__ == "__main__":
    main()
