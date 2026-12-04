"""Converge dedicated guests on a Unix-socket network and install guest modules."""

import argparse
import fcntl
import ipaddress
import os
import shlex
import sys
import tempfile
import time
from network import runtime_units

from guest import (
    PROFILE,
    PROFILE_PATH,
    ROOT,
    STATE,
    run,
    seed,
    service,
    ssh,
    start,
    wait_guest,
)


HOSTS_COMMAND = """sudo sh -ec '
for file in /etc/hosts /etc/cloud/templates/hosts.debian.tmpl; do
    test -f "$file" || continue
    sed -i "/# stean begin/,/# stean end/d" "$file"
    { echo "# stean begin"; cat /etc/hosts.stean; echo "# stean end"; } >> "$file"
done
'"""


def converge(name, role):
    port = role["ssh"]
    base = STATE / ("factory-" + role["os"])
    if not (base / "ready").exists():
        raise ValueError(f"Image preparation incomplete for {role['os']}")
    iso = seed(name, role["ip"], port)
    disk = iso.parent / "root.qcow2"
    if not disk.exists():
        run(
            "qemu-img",
            "create",
            "-f",
            "qcow2",
            "-F",
            "qcow2",
            "-b",
            base / "base.qcow2",
            disk,
            f"{role['disk']}G",
        )
    start(name, disk, iso, port, role["ram"], role["cpu"])
    wait_guest(port)
    for entry in runtime_units(role["ip"], port, PROFILE["subnet"]):
        ssh(
            port,
            "sudo install -d /etc/systemd/network && sudo tee "
            + entry["path"]
            + " >/dev/null",
            input=entry["content"].encode(),
        )
    with tempfile.TemporaryFile() as bundle:
        run(
            "tar",
            "-C",
            ROOT,
            "--exclude=__pycache__",
            "-czf",
            "-",
            "modules",
            "profiles",
            "platform",
            stdout=bundle,
        )
        bundle.seek(0)
        ssh(
            port,
            "sudo install -d /opt/stean && sudo tar xzf - -C /opt/stean",
            stdin=bundle,
        )
    entries = "".join(f"{r['ip']} {label}\n" for label, r in PROFILE["roles"].items())
    ssh(port, "sudo tee /etc/hosts.stean >/dev/null", input=entries.encode())
    ssh(port, HOSTS_COMMAND)
    if name != "viewer":
        ssh(
            port,
            "sudo bash /opt/stean/modules/desktop/target/configure.sh "
            + shlex.quote(name),
        )


def main(names):
    for role in PROFILE["roles"].values():
        assert ipaddress.ip_address(role["ip"]) in ipaddress.ip_network(
            PROFILE["subnet"]
        )
    service(
        "switch",
        [sys.executable, ROOT / "modules/hypervisor/switch.py", STATE / "l2.sock"],
    )
    for attempt in range(50):
        if (STATE / "l2.sock").is_socket():
            break
        time.sleep(0.1)
    for name in names:
        converge(name, PROFILE["roles"][name])

    record = STATE / "installed-profile.new"
    record.write_text(PROFILE_PATH)
    record.replace(STATE / "installed-profile")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("roles", nargs="*")
    args = parser.parse_args()
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        main(args.roles or ["kiosk", "right", "left", "viewer"])
