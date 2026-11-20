"""Render the permitted guest-to-guest edges; control traffic uses another NIC."""

from guest import PROFILE, ssh


def rules(role):
    ip = {k: v["ip"] for k, v in PROFILE["roles"].items()}
    edges = {
        "viewer": [],
        "left": [("viewer", [22]), ("right", [8443, 8445, 17444])],
        "right": [("viewer", [22, 3389])],
        "kiosk": [("left", [3389])],
    }
    statements = [
        "table inet stean_lab {",
        " chain guest_input {",
        "  type filter hook input priority -5; policy accept;",
        '  iifname != "lab0" return',
        "  ct state established,related accept",
        "  ip protocol icmp accept",
    ]
    for peer, ports in edges[role]:
        statements.append(
            f"  ip saddr {ip[peer]} tcp dport {{ "
            + ", ".join(map(str, ports))
            + " } accept"
        )
    statements += ["  counter drop", " }", "}"]
    return "\n".join(statements) + "\n"


def install(role):
    data = rules(role).encode()
    command = """sudo sh -ec '
    mkdir -p /etc/stean
    cat >/etc/stean/network.nft
    cat >/etc/systemd/system/stean-network.service <<UNIT
[Unit]
Description=Stean lab interface ACL
Before=xrdp.service k3s.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -ec "/usr/sbin/nft list table inet stean_lab >/dev/null 2>&1 && /usr/sbin/nft delete table inet stean_lab; exec /usr/sbin/nft -f /etc/stean/network.nft"
[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable stean-network
    systemctl restart stean-network
    '
"""
    ssh(PROFILE["roles"][role]["ssh"], command, input=data)


if __name__ == "__main__":
    for name in PROFILE["roles"]:
        install(name)
