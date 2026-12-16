"""Validate topology before creating disks, units or port forwards."""

from ipaddress import IPv4Network, IPv4Address
import json
import re
from pathlib import Path

SYSTEMS = {"viewer": "ubuntu", "left": "kali", "right": "kali", "kiosk": "ubuntu"}
RESERVED = {32216, 32217, 32218, 32219}


def load_profile(path):
    data = json.loads(Path(path).read_text())
    network = IPv4Network(data["subnet"])
    if any(
        network.overlaps(IPv4Network(cidr))
        for cidr in (
            "10.0.2.0/24",
            "10.42.0.0/16",
            "10.43.0.0/16",
            "192.0.2.0/30",
            "127.0.0.0/8",
        )
    ):
        raise ValueError(
            "Lab subnet overlaps a control, cluster, loopback or dummy network"
        )
    host = data.get("host", {"os": "bazzite"})
    if host.get("os") not in ("bazzite", "kali"):
        raise ValueError("Unsupported workstation host")
    controller = "gamecube" if host["os"] == "kali" else "steam"
    if data.get("controller", controller) != controller:
        raise ValueError("Controller edition does not match the workstation platform")
    data.setdefault("controller", controller)
    if host["os"] == "kali":
        if (
            host.get("runtime") != "persistent"
            or not Path(host.get("mount", "")).is_absolute()
        ):
            raise ValueError("A persistent, UUID-mounted Kali installation is required")
        if not re.fullmatch(
            r"[A-Za-z0-9_][\w.-]*/[A-Za-z0-9_][\w.-]*", host.get("pool", "")
        ):
            raise ValueError("Expected an LVM volume group and pool")
        for key in (
            "workspace",
            "bootGraceSeconds",
            "minRootGiB",
            "minPoolGiB",
            "reserveMiB",
        ):
            if type(host.get(key)) is not int or host[key] < 0:
                raise ValueError(f"Invalid host setting {key}")
    roles = data["roles"]
    if set(roles) != set(SYSTEMS):
        raise ValueError("Define one viewer, left, right and kiosk role")
    addresses, ports, macs = set(), set(), set()
    for name, expected in SYSTEMS.items():
        role = roles[name]
        address = IPv4Address(role["ip"])
        if (
            address not in network
            or address in (network.network_address, network.broadcast_address)
            or address in addresses
        ):
            raise ValueError(f"Invalid or duplicate lab address on {name}")
        port = role["ssh"]
        if (
            type(port) is not int
            or not 1024 <= port <= 65535
            or port in ports | RESERVED
            or port % 256 in macs
        ):
            raise ValueError(f"Reserved or conflicting management port/MAC on {name}")
        if role["os"] != expected or any(
            type(role[k]) is not int or role[k] <= 0 for k in ("ram", "cpu", "disk")
        ):
            raise ValueError(f"Unsupported OS or sizing on {name}")
        addresses.add(address)
        ports.add(port)
        macs.add(port % 256)
    return data
