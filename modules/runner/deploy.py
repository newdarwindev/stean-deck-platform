"""Install staged tools and deploy the isolated runner dispatcher."""

from pathlib import Path
import sys
import hashlib
import subprocess
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import STATE, PROFILE, ssh


def guest_text(port, command, timeout=12):
    return (
        ssh(port, command, stdout=subprocess.PIPE, timeout=timeout)
        .stdout.decode()
        .strip()
    )


def activate_kernel(port, role):
    selected = guest_text(
        port, "sudo bash /opt/stean/modules/desktop/target/select-kernel.sh", timeout=90
    )
    if selected != guest_text(port, "uname -r"):
        boot_path = "cat /proc/sys/kernel/random/boot_id"
        previous = guest_text(port, boot_path)
        print(f"Rebooting {role} into the graphical kernel {selected}", flush=True)
        try:
            ssh(port, "sudo systemctl reboot --no-block", timeout=10)
        except subprocess.CalledProcessError as error:
            if error.returncode != 255:
                raise
        deadline = time.monotonic() + 270
        while time.monotonic() < deadline:
            try:
                if guest_text(port, boot_path) != previous:
                    break
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                pass
            time.sleep(3)
        else:
            raise RuntimeError(f"{role} did not return from its kernel upgrade")
        if guest_text(port, "uname -r") != selected:
            raise RuntimeError(f"{role} did not boot the selected graphical kernel")
    ssh(port, "sudo modprobe virtio_gpu")
    ssh(
        port,
        "sudo timeout 175s bash -ec '"
        "until kubectl --request-timeout=5s get --raw=/readyz >/dev/null 2>&1; "
        "do sleep 2; done; "
        f"exec kubectl wait --for=condition=Ready node/{role} --timeout=170s'",
        timeout=185,
    )


def configure():
    for role in ["right", "left"]:
        port = PROFILE["roles"][role]["ssh"]
        archive = STATE / "cache/kali-tools.tar"
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        receipt = "/var/lib/stean/debs/applied.sha256"
        previous = (
            ssh(
                port,
                "sudo cat " + receipt + " 2>/dev/null || true",
                stdout=subprocess.PIPE,
            )
            .stdout.decode()
            .strip()
        )
        if previous != digest:
            with archive.open("rb") as stream:
                ssh(
                    port,
                    "sudo mkdir -p /var/lib/stean/debs && sudo tar xf - -C /var/lib/stean/debs",
                    stdin=stream,
                )
            ssh(
                port,
                "sudo bash -ec 'cd /var/lib/stean/debs; export DEBIAN_FRONTEND=noninteractive; "
                "dpkg --skip-same-version --auto-deconfigure --unpack ./*.deb; dpkg --configure -a; echo "
                + digest
                + " >applied.sha256'",
            )
        activate_kernel(port, role)
        if role == "right":
            ssh(
                port,
                "sudo bash /opt/stean/modules/runner/install.sh "
                + " ".join(PROFILE["roles"][name]["ip"] for name in ("right", "left")),
            )


if __name__ == "__main__":
    configure()
