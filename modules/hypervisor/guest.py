"""Create standalone NoCloud seed media and user-owned KVM processes."""

import hashlib
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import time
import installation  # noqa: F401 - load the enrolled runtime before reading STATE
from lab_profile import load_profile
from network import mac, runtime_units

ROOT = Path(__file__).resolve().parents[2]
STATE = Path(
    os.environ.get("SDP_STATE", Path.home() / ".local/state/stean-deck-platform")
)
profile_record = STATE / "installed-profile"
PROFILE_PATH = os.environ.get("SDP_PROFILE") or (
    profile_record.read_text().strip()
    if profile_record.is_file()
    else "profiles/bazzite.json"
)
PROFILE = load_profile(ROOT / PROFILE_PATH)
MEDIA = json.loads((ROOT / "platform/media.json").read_text())


def run(*args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def key():
    path = STATE / "access"
    if not path.exists():
        if (STATE / "acceptance.json").exists():
            raise RuntimeError("Missing existing management key")
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path)
    return path


def seed(name, ip=None, port=0):
    path = STATE / name
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    user = dict(
        name="deck",
        shell="/bin/bash",
        groups=["sudo"],
        sudo="ALL=(ALL) NOPASSWD:ALL",
        ssh_authorized_keys=[Path(str(key()) + ".pub").read_text().strip()],
    )
    (path / "user-data").write_text(
        "#cloud-config\n"
        + json.dumps(
            {
                **(
                    {"write_files": runtime_units(ip, port, PROFILE["subnet"])}
                    if ip
                    else {}
                ),
                "users": [user],
                "hostname": name,
                "manage_etc_hosts": True,
                "ssh_pwauth": False,
                "disable_root": True,
                "growpart": {"mode": "auto", "devices": ["/"]},
            }
        )
    )
    (path / "meta-data").write_text(
        json.dumps({"instance-id": "sdp-" + name, "local-hostname": name})
    )
    inputs = ["user-data", "meta-data"]
    if ip:
        network = {"version": 2, "ethernets": {}}
        for i, (label, address) in enumerate(
            [
                ("mgmt0", "10.0.2.15/24"),
                (
                    "lab0",
                    ip + "/" + str(ipaddress.ip_network(PROFILE["subnet"]).prefixlen),
                ),
            ]
        ):
            network["ethernets"][label] = {
                "match": {"macaddress": mac(port, i)},
                "set-name": label,
                "dhcp4": False,
                "dhcp6": False,
                "addresses": [address],
            }
        (path / "network-config").write_text(json.dumps(network))
        inputs.append("network-config")
    elif port:
        network = {
            "version": 2,
            "ethernets": {
                "build0": {
                    "match": {"macaddress": mac(port, 0)},
                    "set-name": "build0",
                    "dhcp4": True,
                }
            },
        }
        (path / "network-config").write_text(json.dumps(network))
        inputs.append("network-config")
    digest = hashlib.sha256(
        b"".join((path / item).read_bytes() for item in inputs)
    ).hexdigest()
    receipt = path / "seed.sha256"
    if (
        (path / "seed.iso").exists()
        and receipt.exists()
        and receipt.read_text() == digest
    ):
        return path / "seed.iso"
    run(
        "xorriso",
        "-as",
        "mkisofs",
        "-quiet",
        "-V",
        "cidata",
        "-J",
        "-r",
        "-o",
        path / "seed.new.iso",
        *inputs,
        cwd=path,
    )
    (path / "seed.new.iso").replace(path / "seed.iso")
    receipt.write_text(digest)
    return path / "seed.iso"


def service(name, args):
    unit = "sdp-" + name
    if not name.startswith("factory-"):
        from service import install

        install(unit, args)
        return
    active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit])
    if active.returncode:
        run("systemd-run", "--user", "--collect", "--unit", unit, "--", *args)


def start(name, disk, seediso, port, memory, cpu, build=False):
    net = (
        "user,id=ctl,restrict="
        + ("off" if build else "on")
        + f",hostfwd=tcp:127.0.0.1:{port}-:22"
    )
    path = STATE / name
    args = [
        "qemu-system-x86_64",
        "-enable-kvm",
        "-machine",
        "q35",
        "-cpu",
        "host",
        "-m",
        str(memory),
        "-smp",
        str(cpu),
        "-name",
        "sdp-" + name,
        "-no-reboot",
        "-qmp",
        f"unix:{path}/qmp.sock,server=on,wait=off",
        "-nodefaults",
        "-vga",
        "virtio",
        "-display",
        "none",
        "-chardev",
        "file,id=serial,path=" + str(path / "serial.log") + ",append=on",
        "-serial",
        "chardev:serial",
        "-device",
        "virtio-rng-pci",
        "-drive",
        f"file={disk},if=virtio,format=qcow2,discard=unmap",
        "-drive",
        f"file={seediso},media=cdrom,readonly=on",
        "-netdev",
        net,
        "-device",
        "virtio-net-pci,netdev=ctl,mac=" + mac(port, 0),
    ]
    if not build:
        args += [
            "-netdev",
            f"stream,id=private,server=off,addr.type=unix,addr.path={STATE}/l2.sock"
            ",reconnect-ms=1000",
            "-device",
            "virtio-net-pci,netdev=private,mac=" + mac(port, 1),
        ]
    if not build and (
        name == "viewer"
        or (
            name in ("left", "right")
            and PROFILE.get("host", {}).get("runtime") != "persistent"
        )
    ):
        args += ["-vnc", "unix:" + str(path / "display.sock")]
    service(name, args)


def ssh_command(port, command, host_alias=None, *, keepalive=False):
    alias = ["-o", "HostKeyAlias=" + host_alias] if host_alias else []
    return [
        "ssh",
        "-q",
        "-T",
        *alias,
        *(
            [
                "-o",
                "ServerAliveInterval=12",
                "-o",
                "ServerAliveCountMax=2",
                "-o",
                "ClearAllForwardings=yes",
            ]
            if keepalive
            else []
        ),
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=5",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=yes"
        if (STATE / "acceptance.json").exists()
        and not host_alias
        and port in {r["ssh"] for r in PROFILE["roles"].values()}
        else "StrictHostKeyChecking=accept-new",
        "-o",
        f"UserKnownHostsFile={STATE}/known_hosts",
        "-i",
        str(key()),
        "-p",
        str(port),
        "deck@127.0.0.1",
        command,
    ]


def ssh(port, command, host_alias=None, **kwargs):
    return run(*ssh_command(port, command, host_alias), **kwargs)


def wait_guest(port, timeout=300, host_alias=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            ssh(port, "true", host_alias=host_alias)
            ssh(
                port,
                "cloud-init status --wait >/dev/null || test $? -eq 2",
                timeout=180,
                host_alias=host_alias,
            )
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            time.sleep(2)
    raise TimeoutError(f"SSH/cloud-init did not become ready on {port}")
