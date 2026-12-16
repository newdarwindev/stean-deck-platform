"""Host runtime release gate. Write a receipt only after every live check succeeds."""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/hypervisor"), str(ROOT / "platform")]
from framebuffer import inspect as inspect_framebuffer
from fingerprint import fingerprint
import fixture_guide
from xrdp import ACTIVE, WINDOWS
from guest import PROFILE, STATE, ssh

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


def verification_gate(platform, managed):
    """Select the live gate by host runtime, never by image-layer presence."""
    if platform == "kali":
        return "persistent"
    if platform == "bazzite":
        return "bazzite"
    return "portable" if managed else "bazzite"


def verify_host():
    release = Path("/etc/os-release").read_text().splitlines()
    if not {"ID=bazzite", "ID=kali"}.intersection(release):
        raise ValueError("A Bazzite or Kali runtime is required")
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
    with socket.socket(socket.AF_UNIX) as display:
        display.settimeout(8)
        display.connect(str(STATE / "viewer/display.sock"))
        assert display.recv(12).startswith(b"RFB "), "Viewer console handshake failed"


def network(role):
    blocked = {
        "viewer": [("left", 3389), ("kiosk", 3389)],
        "right": [("left", 22), ("kiosk", 3389)],
        "left": [("right", 22)],
        "kiosk": [("right", 3389)],
    }[role]
    addresses = [
        ("1.1.1.1", 443),
        ("2606:4700:4700::1111", 443),
        ("10.0.2.2", 22),
        *blocked,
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
    return address


def desktops():
    guest(
        "viewer", "DISPLAY=:0 python3 /opt/stean/modules/desktop/viewer/input_seat.py"
    )
    power = guest("viewer", "DISPLAY=:0 LC_ALL=C xset q")
    if "DPMS is Disabled" not in power or "timeout:  0" not in power:
        raise ValueError("The viewer console must keep its display output active")
    for role in ("left", "right"):
        guest(
            role,
            "sudo -Hu operator python3 -c \"import sys; sys.path.insert(0, '/opt/stean/modules/monitoring'); import sessions; sessions.main()\"",
        )
        guest(
            role,
            "sudo -Hu operator /usr/bin/python3 /opt/stean/modules/monitoring/statusline.py --check",
        )
        guest(
            role,
            "sudo -Hu operator /usr/bin/python3 -B /opt/stean/modules/monitoring/fixture_pad.py --check",
        )
        # A live pane alone can mask a continuously failing supervisor.
        guest(
            role,
            """uid=$(id -u operator)
sudo -Hu operator env XDG_RUNTIME_DIR=/run/user/$uid DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$uid/bus sh -ec '
for name in stean-shell stean-metrics stean-monitor-tmux stean-ui; do
  systemctl --user is-active --quiet "$name"
done
tmux -N -L stean-shell has-session -t =terminal
'""",
        )
    ssh_checks = "; ".join(
        f"ssh -o BatchMode=yes rdp-{n} 'test $(hostname) = {n}'"
        for n in ("left", "right")
    )
    guest("viewer", ssh_checks)
    for name in ("left", "right"):
        version = guest("viewer", f"/usr/local/bin/codex --{name} --version")
        if version != "codex-cli 0.171.0":
            raise ValueError("The viewer cannot reach the pinned Codex on " + name)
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
        "left": (
            "Langfuse Monitor",
            "Isolated kiosk",
            "Codex Agents",
            "Console resources",
            "Dashboard navigation",
            "Deck controls",
        ),
        "right": (
            "STRIX OBSERVE",
            "Codex Agents",
            "Resources",
            "Repositories and Actions",
            "Engineering KPIs",
        ),
    }
    for role, titles in roles.items():
        for attempt in range(30):
            windows = guest(
                role,
                WINDOWS,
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
    guest("right", "sudo -Hu operator tmux list-windows -t observe | grep -q Storage")
    for attempt in range(15):
        node_pane = guest(
            "right", "sudo -Hu operator tmux capture-pane -p -t observe:Overview.0"
        )
        docker_pane = guest(
            "right", "sudo -Hu operator tmux capture-pane -p -t observe:Overview.1"
        )
        if (
            "Ready" in node_pane
            and "stean-sample" in docker_pane
            and "permission denied" not in (node_pane + docker_pane).lower()
        ):
            break
        time.sleep(2)
    else:
        raise ValueError(
            "The signed-in dashboard must display node readiness and the Docker fixture"
        )
    return [
        line
        for line in viewer.splitlines()
        if any(t in line for t in ("Left RDP", "Right RDP", "SSH Workbench"))
    ]


def verify():
    print("Verifying KVM, private sockets and guest network policy", flush=True)
    verify_host()
    guests = {name: network(name) for name in ROLES}
    print("Verifying the two K3s control planes and telemetry paths", flush=True)
    clusters = {}
    for name in ("left", "right"):
        clusters[name] = guest(
            name, "sudo kubectl get ns kube-system -o jsonpath='{.metadata.uid}'"
        )
        guest(
            name,
            "systemctl is-active --quiet stean-memory; "
            "sudo -Hu operator env XDG_RUNTIME_DIR=/run/user/$(id -u operator) systemctl --user is-active --quiet stean-metrics; "
            "sudo kubectl wait --for=condition=Ready node/$(hostname) --timeout=30s; "
            "sudo kubectl -n stean-sources rollout status deploy/source --timeout=45s; "
            "systemctl is-active --quiet stean-source-forward; "
            "if systemctl is-active --quiet stean-synthetic-turn.timer || "
            "systemctl is-enabled --quiet stean-synthetic-turn.timer 2>/dev/null || "
            "systemctl is-active --quiet stean-synthetic-turn.service; then exit 1; fi",
        )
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
    traces = json.loads(
        guest(
            "left",
            "sudo -Hu operator python3 -B /opt/stean/modules/monitoring/left/probe.py",
        )
    )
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
    for slot in (0, 2):
        unit = f"sdp-slot@{slot}"
        guest(
            "right",
            f"systemctl is-active --quiet {unit}; inv=$(systemctl show {unit} -p InvocationID --value); "
            'sudo journalctl _SYSTEMD_INVOCATION_ID="$inv" --no-pager -o cat | grep -Fx STEAN_JOB_PASS',
        )
    guest(
        "right",
        """test "$(sudo docker inspect -f '{{.State.Running}}' stean-sample)" = true
sudo -Hu operator env XDG_RUNTIME_DIR=/run/user/$(id -u operator) podman ps --format '{{.Names}}' | grep -Fx stean-sample
sudo kubectl rollout status deploy/runner-observer-fixture --timeout=45s""",
    )
    frames = desktops()
    frame_rectangles = json.loads(
        guest(
            "viewer",
            "DISPLAY=:0 python3 - --viewer",
            (ROOT / "tests/frames.py").read_bytes(),
        )
    )
    guest("left", "sudo systemctl start stean-health.service")
    health = json.loads(guest("left", "cat /var/lib/stean-health/health.json"))
    assert (
        health["cluster"] == clusters["left"]
        and health["s3"] == "Verified signed object read"
    )
    assert health["volume"]["usedBytes"] > 0
    assert all(
        health[name]["capacityBytes"] == 64 * 1024**2
        for name in ("ingestionQueue", "sourceQueue")
    )
    s3_digest = guest(
        "left",
        "sudo python3 -c \"import sys; sys.path.insert(0,'/opt/stean/modules/monitoring/left'); from health import object_digest; print(object_digest())\"",
    )
    guest(
        "right",
        "sudo -Hu operator python3 -",
        (ROOT / "tests/dashboard_guest.py").read_bytes(),
    )
    guest("left", "sudo -Hu operator python3 /opt/stean/modules/telemetry/replay.py")
    display = guest(
        "left",
        ACTIVE,
    )
    if not __import__("re").fullmatch(r":\d+(?:\.\d+)?", display):
        raise ValueError("Missing active left display")
    for probe in ("monitor_guest.py", "panel_resize.py"):
        guest(
            "left",
            f"sudo -Hu operator env DISPLAY={display} NO_AT_BRIDGE=1 python3 -",
            (ROOT / "tests" / probe).read_bytes(),
        )

    browsers = json.loads(
        guest(
            "left",
            f"sudo -Hu operator env DISPLAY={display} XDG_RUNTIME_DIR=/run/user/$(id -u operator) python3 - native",
            (ROOT / "tests/guest_desktop.py").read_bytes(),
        )
    )

    return {
        "browsers": browsers,
        "fixtureGuideSHA256": fixture_guide.verify_guests(
            STATE / "cache/fixture-guide", fingerprint(ROOT), guest
        ),
        "testedAt": datetime.now(timezone.utc).isoformat(),
        "sourceSHA256": fingerprint(ROOT),
        "guests": guests,
        "clusterUIDs": clusters,
        "verifiedSourceTraces": traces,
        "readyDeployments": DEPLOYMENTS,
        "services": services,
        "tokscaleImageID": actual_image,
        "successfulSlots": [0, 2],
        "viewerFrames": frames,
        "viewerOuterRectangles": frame_rectangles,
        "viewerFramebuffer": inspect_framebuffer(STATE, frame_rectangles),
        "storageAndTelemetry": health,
        "objectSHA256": s3_digest,
    }


if __name__ == "__main__":
    managed = (STATE / "cache/workstation-images/manifest.json").exists()
    gate = verification_gate(PROFILE.get("host", {}).get("os", "bazzite"), managed)
    if gate == "persistent":
        report = verify()
    elif gate == "portable":
        # Only a virgin portable image needs explicit first-turn records.
        if not (STATE / "acceptance.json").exists():
            from mock_check import mock_llm

            mock_llm(guest)
        report = verify()
        report["portableConsoles"] = {
            role: json.loads(
                guest(
                    role,
                    f"sudo python3 - {role}",
                    (ROOT / "tests/guest_console.py").read_bytes(),
                )
            )
            for role in ("left", "right")
        }
    else:
        from bazzite_gate import verify as verify_bazzite

        report = verify_bazzite()
    if managed or PROFILE.get("host", {}).get("os") == "kali":
        import image_gate

        report["workstationImages"] = image_gate.verify(STATE, PROFILE, guest)
    path = STATE / "acceptance.json"
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(report, indent=2) + "\n")
    history = STATE / "receipts"
    history.mkdir(mode=0o700, exist_ok=True)
    for data in ([path.read_bytes()] if path.exists() else []) + [tmp.read_bytes()]:
        archive = history / (hashlib.sha256(data).hexdigest() + ".json")
        try:
            with archive.open("xb") as stream:
                stream.write(data)
        except FileExistsError:
            pass
        if archive.read_bytes() != data:
            raise ValueError("Receipt archive digest mismatch")
    os.replace(tmp, path)
    print("Stean Deck deployment passed ·", path)
