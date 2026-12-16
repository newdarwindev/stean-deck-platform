"""Pair new guest identities through the host-only, public-key SSH control channel."""

import json
from pathlib import Path
import secrets
import shlex
import sys
import time
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import PROFILE, STATE, ROOT, ssh

roles = PROFILE["roles"]


def remote(name, cmd, data=None):
    return ssh(roles[name]["ssh"], cmd, input=data, stdout=subprocess.PIPE).stdout


def write(name, path, data, user="deck", mode="0600"):
    dest = shlex.quote(path)
    remote(
        name,
        f"sudo install -o {user} -g {user} -m {mode} /dev/null {dest} && sudo tee {dest} >/dev/null",
        data,
    )


def pair():
    if (STATE / "acceptance.json").exists():
        raise ValueError(
            "Existing pairings are preserved. Refresh from the controller."
        )
    remote(
        "viewer",
        "install -d -m 700 ~/.ssh ~/.config/lima-remote-desktop; test -e ~/.ssh/rdp || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/rdp",
    )
    pub = remote("viewer", "cat ~/.ssh/rdp.pub")
    known = []
    config = []
    settings = []
    credentials = {}
    for name in ["left", "right"]:
        alias = "rdp-" + name
        remote(
            name,
            "sudo -Hu operator sh -c 'umask 077; mkdir -p ~/.ssh; cat > ~/.ssh/authorized_keys'",
            pub,
        )
        hostkey = (
            remote(name, "cat /etc/ssh/ssh_host_ed25519_key.pub").decode().split()[:2]
        )
        known.append(" ".join([roles[name]["ip"], *hostkey]))
        config.append(
            f"Host {alias}\n  HostName {roles[name]['ip']}\n  User operator\n  IdentityFile ~/.ssh/rdp\n  IdentitiesOnly yes\n  StrictHostKeyChecking yes\n"
        )
        cert = (
            remote(
                name, "openssl x509 -in /etc/xrdp/stean.crt -noout -fingerprint -sha256"
            )
            .decode()
            .strip()
            .split("=")[1]
        )
        settings += [
            f"{name.upper()}_CERT_SHA256={cert}",
            f"{name.upper()}_RDP_USER=operator",
        ]
        credentials[alias] = (
            remote(name, "sudo cat /var/lib/stean/rdp-pass").decode().strip()
        )
    settings.append("RIGHT_RDP_HOST=" + roles["right"]["ip"])
    write("viewer", "/home/deck/.ssh/config", "\n".join(config).encode())
    write("viewer", "/home/deck/.ssh/known_hosts", ("\n".join(known) + "\n").encode())
    write(
        "viewer",
        "/home/deck/.config/lima-remote-desktop/targets.env",
        ("\n".join(settings) + "\n").encode(),
    )
    remote("left", "sudo -Hu operator mkdir -p /home/operator/.config/stean")
    fingerprint = (
        remote(
            "kiosk", "openssl x509 -in /etc/xrdp/stean.crt -noout -fingerprint -sha256"
        )
        .strip()
        .split(b"=")[1]
    )
    write(
        "left", "/home/operator/.config/stean/kiosk.pin", fingerprint, user="operator"
    )
    write(
        "left",
        "/home/operator/.config/stean/kiosk.pass",
        remote("kiosk", "sudo cat /var/lib/stean/rdp-pass"),
        user="operator",
    )
    monitor = json.loads(
        remote("left", "sudo cat /home/operator/.config/stean/monitor.json")
    )
    monitor["origin"] = "https://left:8443"
    remote("right", "sudo -Hu operator mkdir -p /home/operator/.config/stean")
    write(
        "right",
        "/home/operator/.config/stean/monitor.json",
        json.dumps(monitor).encode(),
        user="operator",
    )
    write(
        "right",
        "/usr/local/share/ca-certificates/stean-ca.crt",
        remote("left", "sudo cat /var/lib/stean/certs/ca.crt"),
        user="root",
        mode="0644",
    )
    remote("right", "sudo update-ca-certificates >/dev/null")
    master = STATE / "keyring-master"
    if not master.exists():
        with open(
            master, "x", opener=lambda p, f: __import__("os").open(p, f, 0o600)
        ) as stream:
            stream.write(secrets.token_hex(32))
    credentials["master"] = master.read_text()
    subprocess.run(
        [sys.executable, ROOT / "platform/refresh.py", "--first-boot"], check=True
    )
    for attempt in range(45):
        try:
            remote(
                "viewer",
                "python3 /opt/stean/modules/desktop/viewer/secret-service.py enroll",
                json.dumps(credentials).encode(),
            )
            break
        except subprocess.CalledProcessError:
            time.sleep(1)
    else:
        raise TimeoutError("Viewer secret service did not accept enrollment")


if __name__ == "__main__":
    pair()
