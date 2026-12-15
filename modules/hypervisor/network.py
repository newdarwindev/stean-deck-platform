"""Generate persistent networkd units for the two virtual NICs of a runtime role."""

from ipaddress import ip_network


def mac(port, index):
    return f"52:54:00:44:{port % 256:02x}:{index:02x}"


def runtime_units(ip, port, subnet):
    prefix = ip_network(subnet).prefixlen
    addresses = ("10.0.2.15/24", f"{ip}/{prefix}")
    files = []
    for index, (name, address) in enumerate(zip(("mgmt0", "lab0"), addresses)):
        # virtio supplies a current MAC. Drivers may expose no permanent hardware MAC.
        match = f"[Match]\nMACAddress={mac(port, index)}\n"
        content = (
            match + "\n"
            "[Link]\nRequiredForOnline=no\n\n"
            f"[Network]\nAddress={address}\nDHCP=no\nIPv6AcceptRA=no\nLinkLocalAddressing=no\n"
        )
        files.append(
            {
                "path": f"/etc/systemd/network/05-stean-{name}.network",
                "permissions": "0644",
                "content": content,
            }
        )
        files.append(
            {
                "path": f"/etc/systemd/network/05-stean-{name}.link",
                "permissions": "0644",
                "content": match + f"\n[Link]\nNamePolicy=\nName={name}\n",
            }
        )
    return files
