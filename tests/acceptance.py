"""Bazzite release gate. Write a receipt only after every live check succeeds."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
from uuid import UUID
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/hypervisor"), str(ROOT / "platform")]
from fingerprint import fingerprint
from guest import PROFILE, STATE, ssh
from telemetry_check import telemetry
from inner_check import desktop
from mock_check import mock_llm

ROLES = PROFILE["roles"]
DEPLOYMENTS = (
    "langfuse-web",
    "langfuse-worker",
    "homarr-workload",
    "codex-otel-collector",
    "langfuse-redis",
    "langfuse-s3-all-in-one",
    "tokscale-hub",
    "tokscale-gateway",
    "private-app-gateway",
)


def guest(role, command, data=None, *, timeout=100):
    return (
        ssh(
            ROLES[role]["ssh"],
            "set -eu\ncd /\n" + command,
            input=data,
            stdout=subprocess.PIPE,
            timeout=timeout,
        )
        .stdout.decode()
        .strip()
    )


def verify_host():
    if "ID=bazzite" not in Path("/etc/os-release").read_text().splitlines():
        raise ValueError("Bazzite runtime required")
    running = subprocess.check_output(
        [
            "systemctl",
            "--user",
            "list-units",
            "--state=active",
            "--no-legend",
            "--plain",
            "sdp-factory*",
        ],
        text=True,
    )
    if running.strip():
        raise ValueError("A networked image factory is still running")
    for name, role in ROLES.items():
        pid = int(
            subprocess.check_output(
                [
                    "systemctl",
                    "--user",
                    "show",
                    "sdp-" + name,
                    "-p",
                    "MainPID",
                    "--value",
                ]
            )
        )
        args = Path(f"/proc/{pid}/cmdline").read_bytes().decode().split("\0")
        networks = [args[i + 1] for i, arg in enumerate(args) if arg == "-netdev"]
        assert "-enable-kvm" in args and len(networks) == 2, name
        assert int(args[args.index("-m") + 1]) == role["ram"], name
        assert any(
            n.startswith("stream,") and str(STATE / "l2.sock") in n for n in networks
        ), name
        binding = f"hostfwd=tcp:127.0.0.1:{role['ssh']}-:22"
        assert any(
            n.startswith("user,") and "restrict=on" in n and binding in n
            for n in networks
        ), name
    for role in ("viewer", "left", "right"):
        path = STATE / role / "display.sock"
        mode = path.stat().st_mode
        assert stat.S_ISSOCK(mode) and mode & 0o077 == 0, role
        with socket.socket(socket.AF_UNIX) as display:
            display.settimeout(8)
            display.connect(str(path))
            assert display.recv(12).startswith(b"RFB "), (
                f"{role} console handshake failed"
            )


def network(role):
    blocked = {
        "viewer": [("left", 3389), ("kiosk", 3389)],
        "right": [("left", 22), ("kiosk", 3389)],
        "left": [("right", 22), ("right", 17382)],
        "kiosk": [("right", 3389)],
    }[role]
    addresses = [
        ("1.1.1.1", 443),
        ("2606:4700:4700::1111", 443),
        ("10.0.2.2", 22),
        *((ROLES[peer]["ip"], port) for peer, port in blocked),
    ]
    script = (
        "import socket\nfor endpoint in "
        + repr(addresses)
        + """:
    try: connection=socket.create_connection(endpoint,1.5)
    except OSError: continue
    connection.close()
    raise ValueError(f'Unexpected TCP connection to {endpoint}')
"""
    )
    guest(
        role,
        "test -s /etc/systemd/network/05-stean-mgmt0.network; test -s /etc/systemd/network/05-stean-lab0.network; systemctl is-active --quiet stean-network; sudo nft list table inet stean_lab >/dev/null; python3 -",
        script.encode(),
    )
    hostname, address = guest(
        role, "hostname; ip -o -4 addr show dev lab0 | awk '{print $4}'"
    ).splitlines()
    assert hostname == role and address.split("/")[0] == ROLES[role]["ip"]
    if role == "left":
        kiosk_addresses = guest(role, "getent ahostsv4 kiosk").splitlines()
        assert {line.split()[0] for line in kiosk_addresses} == {ROLES["kiosk"]["ip"]}
    return address


def viewer_geometry():
    return json.loads(
        guest(
            "viewer",
            "DISPLAY=:0 python3 -",
            rb"""import json
import re
import subprocess

def run(*args):
    return subprocess.check_output(args, text=True)

def frame(window):
    extents = run("xprop", "-id", window, "_NET_FRAME_EXTENTS").split("=", 1)[1]
    left, right, top, bottom = map(int, extents.split(","))
    info = run("xwininfo", "-id", window)
    x, y, width, height = (
        int(re.search(r"^\s*" + field + r":\s+(-?\d+)", info, re.M)[1])
        for field in ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")
    )
    return [x - left, y - top, width + left + right, height + top + bottom]

titles = ("Left RDP", "Right RDP", "SSH Workbench")
windows = run("wmctrl", "-lx").splitlines()
print(json.dumps({
    title: frame(next(line.split()[0] for line in windows if line.endswith(" " + title)))
    for title in titles
}))
""",
        )
    )


def desktops():
    ssh_checks = "; ".join(
        f"ssh -o BatchMode=yes rdp-{n} 'test $(hostname) = {n}'"
        for n in ("left", "right")
    )
    guest("viewer", ssh_checks)
    for attempt in range(45):
        viewer = guest("viewer", "DISPLAY=:0 wmctrl -lGx")
        if all(title in viewer for title in ("Left RDP", "Right RDP", "SSH Workbench")):
            break
        time.sleep(2)
    else:
        raise ValueError("The expected three viewer windows were not present")
    children = guest(
        "viewer",
        """for pid in $(tmux list-panes -t '=remote-ssh' -F '#{pane_pid}'); do
        ps -o comm= --ppid "$pid"; done""",
    ).split()
    assert children.count("ssh") == 2, "Both panes must have live SSH children"
    roles = {
        "left": ("Langfuse Monitor", "Isolated kiosk", "Codex Agents"),
        "right": ("STRIX OBSERVE", "Codex Agents"),
    }
    for role, titles in roles.items():
        for attempt in range(30):
            windows = guest(
                role,
                """for session in $(loginctl list-sessions --no-legend | awk '$3=="operator" {print $1}'); do
    service=$(loginctl show-session "$session" -p Service --value)
    state=$(loginctl show-session "$session" -p State --value)
    if test "$service" = xrdp-sesman && test "$state" = active; then
        display=$(loginctl show-session "$session" -p Display --value)
        sudo -Hu operator env DISPLAY="$display" wmctrl -lx || true
    fi
done""",
            )
            if all(title in windows for title in titles):
                break
            time.sleep(2)
        else:
            raise ValueError("Missing target windows on " + role)
    guest(
        "kiosk",
        "pgrep -u operator -x xfce4-session >/dev/null; swapon --noheadings --show=NAME | grep -Fx /var/lib/stean/kiosk.swap",
    )
    expected_frames = {
        "Left RDP": [0, 0, 960, 864],
        "Right RDP": [960, 0, 960, 864],
        "SSH Workbench": [0, 864, 1920, 336],
    }
    for attempt in range(15):
        geometry = viewer_geometry()
        if geometry == expected_frames:
            break
        time.sleep(1)
    else:
        raise ValueError(
            f"The viewer frames differ from the Lima reference: {geometry}"
        )
    guest("right", "sudo -Hu operator tmux list-windows -t observe | grep -q Storage")
    for attempt in range(15):
        node_pane = guest(
            "right", "sudo -Hu operator tmux capture-pane -p -t observe:Overview.0"
        )
        docker_pane = guest(
            "right", "sudo -Hu operator tmux capture-pane -p -t observe:Overview.1"
        )
        runner_pane = guest(
            "right", "sudo -Hu operator tmux capture-pane -p -t observe:Overview.3"
        )
        if (
            "Ready" in node_pane
            and "stean-sample" in docker_pane
            and "stean/checks" in runner_pane
            and "completed" in runner_pane
            and "permission denied" not in (node_pane + docker_pane).lower()
        ):
            break
        time.sleep(2)
    else:
        raise ValueError(
            "The signed-in dashboard must display the node, Docker workload and runner inventory"
        )
    return geometry


def verify():
    print("Verifying KVM, private sockets and guest network policy", flush=True)
    verify_host()
    guests = {name: network(name) for name in ROLES}
    print("Verifying the two K3s control planes and telemetry paths", flush=True)
    clusters = {}
    traces = {}
    for name in ("left", "right"):
        clusters[name] = guest(
            name, "sudo kubectl get ns kube-system -o jsonpath='{.metadata.uid}'"
        )
        guest(
            name,
            "sudo kubectl wait --for=condition=Ready node/$(hostname) --timeout=30s; "
            "sudo kubectl -n stean-sources rollout status deploy/source --timeout=45s; "
            "systemctl is-active --quiet stean-source-forward stean-synthetic-turn.timer; "
            "sudo systemctl start stean-synthetic-turn",
        )
        traces[name] = UUID(
            guest(
                name,
                "sudo -Hu operator cat /home/operator/.local/state/stean/last-source-trace",
            )
        ).hex
    assert len(set(clusters.values())) == 2, "Distinct cluster identities required"
    for dep in DEPLOYMENTS:
        guest(
            "left", f"sudo kubectl -n stean rollout status deploy/{dep} --timeout=60s"
        )
    for dep in (
        "langfuse-postgresql",
        "langfuse-clickhouse-0-0",
        "langfuse-keeper-0",
        "tokscale-postgres",
    ):
        guest("left", f"sudo kubectl -n stean rollout status sts/{dep} --timeout=60s")
    print(
        "Checking Homarr content, Tokscale authentication, database migrations and stored turns",
        flush=True,
    )
    services = json.loads(
        guest("left", "sudo python3 -", (ROOT / "tests/guest_services.py").read_bytes())
    )
    device_ids = {}
    offline_usage = {}
    for role in ("left", "right"):
        guest(role, "systemctl is-active --quiet stean-usage.timer")
        device_ids[role] = json.loads(
            guest(
                role,
                """
sudo -Hu operator cat /home/operator/.config/stean/usage/tokscale/device.json
        """,
            )
        )["id"]
        report = json.loads(
            guest(
                role,
                "sudo -Hu operator bash /opt/stean/modules/telemetry/local-usage.sh json",
            )
        )
        assert report["totalInput"] > 0 and report["totalOutput"] > 0
        assert {entry["client"] for entry in report["entries"]} == {"codex"}
        offline_usage[role] = {
            key: report[key] for key in ("totalInput", "totalOutput")
        }
    services["offlineCodexUsage"] = offline_usage
    assert {row["name"]: row["id"] for row in services["usageDevices"]} == {
        "Stean " + role: ident for role, ident in device_ids.items()
    }
    guest(
        "right",
        """
test "$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5     https://left:8445/api/users/stean-fixture/devices)" = 401
test "$(curl -sS -o /dev/null -w '%{http_code}' --max-time 5     -X POST -H 'Content-Type: application/json' -d '{}' https://left:8445/api/submit)" = 401
""",
    )
    guest(
        "left",
        "sudo -Hu operator python3 /opt/stean/modules/monitoring/left/probe.py "
        + " ".join(traces.values()),
    )
    print("Checking routed project data and diagnostic redaction", flush=True)
    project_routing = telemetry(guest, (ROOT / "tests/guest_telemetry.py").read_bytes())
    print(
        "Checking nested jobs, container workloads and graphical sessions", flush=True
    )
    expected_image = (STATE / "cache/tokscale-config.sha256").read_text().strip()
    actual_image = guest(
        "left",
        "sudo kubectl -n stean get pods -l app=tokscale-hub -o jsonpath='{.items[0].status.containerStatuses[0].imageID}'",
    )
    if actual_image != expected_image:
        raise ValueError(
            "Tokscale pod differs from the image built from the locked source"
        )
    runner = json.loads(
        # Qualification waits for several consecutive VM starts and teardowns.
        guest(
            "right",
            "sudo python3 -",
            (ROOT / "tests/guest_runner.py").read_bytes(),
            timeout=210,
        )
    )
    guest(
        "right",
        """test "$(sudo docker inspect -f '{{.State.Running}}' stean-sample)" = true
sudo -Hu operator env XDG_RUNTIME_DIR=/run/user/$(id -u operator) podman ps --format '{{.Names}}' | grep -Fx stean-sample
sudo kubectl rollout status deploy/runner-observer-fixture --timeout=45s""",
    )
    print(
        "Checking live storage, guest health reports and retained pod logs", flush=True
    )
    health_checks = {}
    for role in ("left", "right"):
        result = guest(
            role,
            f"sudo bash -s -- {role}",
            (ROOT / "tests/guest_health.sh").read_bytes(),
        )
        health_checks[role] = json.loads(result.splitlines()[-1])
    print("Checking real Codex turns using the private mock LLM", flush=True)
    mocked_turns = mock_llm(guest)
    frames = desktops()
    print(
        "Checking inner RDP frames, observation recovery and native dashboard panes",
        flush=True,
    )
    inner = desktop(guest)
    print("Checking local graphical seats and console profiles", flush=True)
    console = {
        role: json.loads(
            guest(
                role,
                f"sudo python3 - {role}",
                (ROOT / "tests/guest_console.py").read_bytes(),
            )
        )
        for role in ("left", "right")
    }
    return {
        "testedAt": datetime.now(timezone.utc).isoformat(),
        "sourceSHA256": fingerprint(ROOT),
        "guests": guests,
        "clusterUIDs": clusters,
        "verifiedSourceTraces": traces,
        "projectRouting": project_routing,
        "readyDeployments": DEPLOYMENTS,
        "services": services,
        "tokscaleImageID": actual_image,
        "runner": runner,
        "guestHealth": health_checks,
        "viewerFrames": frames,
        "innerDesktop": inner,
        "localConsoles": console,
        "mockedCodexTurns": mocked_turns,
    }


if __name__ == "__main__":
    report = verify()
    path = STATE / "acceptance.json"
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(report, indent=2) + "\n")
    os.replace(tmp, path)
    print("Bazzite deployment passed ·", path)
