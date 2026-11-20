"""Create standalone NoCloud seed media and user-owned KVM processes."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
STATE = Path(os.environ.get("SDP_STATE", Path.home() / ".local/state/stean-deck-platform"))
PROFILE = json.loads((ROOT / os.environ.get("SDP_PROFILE", "profiles/bazzite.json")).read_text())
MEDIA = json.loads((ROOT / "platform/media.json").read_text())


def run(*args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def key():
    path = STATE / "access"
    if not path.exists():
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path)
    return path


def mac(port, index):
    return f"52:54:00:44:{port % 256:02x}:{index:02x}"


def seed(name, ip=None, port=0):
    path = STATE / name
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    user = dict(name="deck", shell="/bin/bash", groups=["sudo"], sudo="ALL=(ALL) NOPASSWD:ALL",
                ssh_authorized_keys=[Path(str(key()) + ".pub").read_text().strip()])
    (path / "user-data").write_text("#cloud-config\n" + json.dumps({
        "users": [user], "hostname": name, "manage_etc_hosts": True,
        "ssh_pwauth": False, "disable_root": True, "growpart": {"mode": "auto", "devices": ["/"]},
    }))
    (path / "meta-data").write_text(json.dumps({"instance-id": "sdp-" + name, "local-hostname": name}))
    inputs = ["user-data", "meta-data"]
    if ip:
        network = {"version": 2, "ethernets": {}}
        for i, (label, address) in enumerate([("mgmt0", "10.0.2.15/24"), ("lab0", ip + "/24")]):
            network["ethernets"][label] = {"match": {"macaddress": mac(port, i)}, "set-name": label,
                                          "dhcp4": False, "dhcp6": False, "addresses": [address]}
        (path / "network-config").write_text(json.dumps(network))
        inputs.append("network-config")
    digest = hashlib.sha256(b"".join((path/item).read_bytes() for item in inputs)).hexdigest()
    receipt = path / "seed.sha256"
    if (path/"seed.iso").exists() and receipt.exists() and receipt.read_text()==digest:
        return path/"seed.iso"
    run("xorriso", "-as", "mkisofs", "-quiet", "-V", "cidata", "-J", "-r",
        "-o", path / "seed.new.iso", *inputs, cwd=path)
    (path / "seed.new.iso").replace(path / "seed.iso")
    receipt.write_text(digest)
    return path / "seed.iso"


def service(name, args):
    unit = "sdp-" + name
    if not name.startswith("factory-"):
        from service import install
        install(unit,args)
        return
    active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit])
    if active.returncode:
        run("systemd-run", "--user", "--collect", "--unit", unit, "--", *args)


def start(name, disk, seediso, port, memory, cpu, build=False):
    net = "user,id=ctl,restrict=" + ("off" if build else "on") + f",hostfwd=tcp:127.0.0.1:{port}-:22"
    path = STATE / name
    args = ["qemu-system-x86_64", "-enable-kvm", "-machine", "q35", "-cpu", "host",
            "-m", str(memory), "-smp", str(cpu), "-name", "sdp-" + name, "-no-reboot",
            "-nodefaults", "-vga", "virtio", "-display", "none", "-serial", "file:" + str(path / "serial.log"),
            "-device", "virtio-rng-pci", "-drive", f"file={disk},if=virtio,format=qcow2,discard=unmap",
            "-drive", f"file={seediso},media=cdrom,readonly=on", "-netdev", net, "-device",
            "virtio-net-pci,netdev=ctl,mac=" + mac(port, 0)]
    if not build:
        args += ["-netdev", f"stream,id=private,server=off,addr.type=unix,addr.path={STATE}/l2.sock",
                 "-device", "virtio-net-pci,netdev=private,mac=" + mac(port, 1)]
    if name == "viewer":
        args += ["-vnc", "unix:" + str(path / "display.sock")]
    service(name, args)


def ssh(port, command, **kwargs):
    return run("ssh", "-q", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
               "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=accept-new",
               "-o", f"UserKnownHostsFile={STATE}/known_hosts", "-i", key(),
               "-p", port, "deck@127.0.0.1", command, **kwargs)


def wait_guest(port, timeout=300):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            ssh(port, "true")
            ssh(port, "cloud-init status --wait >/dev/null || test $? -eq 2", timeout=180)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            time.sleep(2)
    raise TimeoutError(f"SSH/cloud-init did not become ready on {port}")
