"""Converge the accepted Kali installation without rebuilding disks, clusters or secrets."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from fingerprint import fingerprint
from images import Images, tracked
import ui_deps
import audio_packages
from qualify import ROOT, qualify, receipt, require

from guest import PROFILE, PROFILE_PATH, STATE, run, service, ssh, start, wait_guest

ROLES = PROFILE["roles"]


def remote(role, command, data=None, timeout=120, stream=None):
    return (
        ssh(
            ROLES[role]["ssh"],
            "set -eu\n" + command,
            input=data,
            stdin=stream,
            stdout=subprocess.PIPE,
            timeout=timeout,
        )
        .stdout.decode()
        .strip()
    )


def publish(path, text):
    tmp = path.with_suffix(".new")
    tmp.write_text(text)
    tmp.replace(path)


def digest(paths):
    sha = hashlib.sha256()
    for path in sorted(paths):
        sha.update(
            path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest()
        )
    return sha.hexdigest()


def reconcile_guests(baseline):
    service(
        "switch",
        [sys.executable, ROOT / "modules/hypervisor/switch.py", STATE / "l2.sock"],
    )
    for name in ("left", "kiosk", "right", "viewer"):
        spec = ROLES[name]
        path = STATE / name
        start(
            name,
            path / "root.qcow2",
            path / "seed.iso",
            spec["ssh"],
            spec["ram"],
            spec["cpu"],
        )
        wait_guest(spec["ssh"])
        identity = remote(name, "hostname -s")
        require(identity == name, f"Expected {name}, found {identity}")
    for name, uid in baseline["clusterUIDs"].items():
        identity = remote(
            name,
            "sudo timeout 150s sh -ec 'until kubectl --request-timeout=5s get --raw=/readyz >/dev/null 2>&1; do sleep 3; done'; "
            "sudo kubectl get ns kube-system -o jsonpath='{.metadata.uid}'",
            timeout=170,
        )
        require(
            identity == uid, f"Unexpected cluster identity on {name}, refusing updates"
        )
        remote(name, "sudo kubectl -n stean-sources get pvc queue >/dev/null")
    remote(
        "left",
        "sudo kubectl -n stean get pvc otel-queue langfuse-s3-all-in-one-data >/dev/null",
    )


def install_package():
    images = Images(STATE, PROFILE, build=True)
    images.describe()
    for role in ROLES:
        images.apply(role, remote)


# The only changes across this migration remove canned writes and relabel usage.
# Require both complete digests before adopting an existing collector installation.
BEFORE_SAMPLE_RETIREMENT = (
    "1bc20a3d66c756c851ef3eac7335714e70508b3aa22a4d06b81f39f365b2ab1f"
)
AFTER_SAMPLE_RETIREMENT = (
    "217abaaf4a57cecb24cf022956cab012c9a5a8311f184e1cb967f76c346f1a61"
)


def reconcile_telemetry():
    files = tracked()
    paths = [
        p
        for p in files
        if p.parent.name in ("telemetry", "workloads")
        or p.name in ("desktop-tools.json", "tools.py")
    ]
    # Updating sample content must not redeploy the collectors or gateways.
    fixtures = [p for p in paths if p.name.startswith("mock_")]
    core = digest(set(paths) - set(fixtures))
    assets = [p for p in files if ROOT / "modules/telemetry/fixtures" in p.parents]
    version = f"v2:{core}:{digest(fixtures + assets)}"
    marker = STATE / "split-telemetry.sha256"
    current = marker.read_text() if marker.is_file() else ""
    if current == version:
        return
    if not assets and current == digest(paths):
        # Adopt the previous complete digest without changing running services.
        publish(marker, version)
        return
    retirement = core == AFTER_SAMPLE_RETIREMENT and current.startswith(
        f"v2:{BEFORE_SAMPLE_RETIREMENT}:"
    )
    if current.startswith(f"v2:{core}:") or retirement:
        print("Updating only the loopback fixture services", flush=True)
        for role in ("left", "right"):
            remote(
                role,
                "sudo systemctl restart stean-mock-llm && "
                "curl -fs --retry 5 --retry-connrefused --retry-delay 1 "
                "--max-time 3 http://127.0.0.1:17601/healthz >/dev/null",
            )
    else:
        print("Checking pinned CLI tools and project routing", flush=True)
        run(sys.executable, ROOT / "modules/desktop/tools.py")
        remote(
            "left", "sudo python3 /opt/stean/modules/workloads/refresh.py", timeout=360
        )
        run(sys.executable, ROOT / "modules/telemetry/install.py")
    for role in ("left", "right"):
        remote(
            role,
            "systemctl is-active --quiet stean-mock-llm stean-usage.timer; "
            "sudo -Hu operator /usr/local/bin/codex --version",
        )
    publish(marker, version)


def reconcile_homarr():
    """Add the pinned overview widget while preserving existing board layout."""
    remote("left", "sudo python3 /opt/stean/modules/workloads/homarr.py", timeout=120)


def reconcile_runner_fixture_api():
    """Keep the right guest's read-only runner dashboard data source available."""
    remote("right", "sudo bash /opt/stean/modules/runner/provider.sh")


def migrate_launcher():
    """Retire only the pre-systemd launcher and its direct, known console child."""
    if (
        subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", "sdp-workspace"]
        ).returncode
        == 0
    ):
        return
    candidates = {}
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.owner() != os.environ["USER"]:
                continue
            cmd = (proc / "cmdline").read_bytes().split(b"\0")
            for stem in ("workspace", "console"):
                if cmd == [
                    b"/usr/bin/python3",
                    os.fsencode(ROOT / f"modules/desktop/{stem}.py"),
                    b"",
                ]:
                    candidates[int(proc.name)] = (
                        stem,
                        int((proc / "stat").read_text().split()[3]),
                    )
        except (OSError, ValueError, KeyError):
            continue
    for pid, (kind, _) in candidates.items():
        if kind == "workspace":
            os.kill(pid, signal.SIGTERM)
            for child, (other, parent) in candidates.items():
                if parent == pid and other == "console":
                    os.kill(child, signal.SIGTERM)


def restart_viewer():
    # The legacy startup is in a LightDM session scope. A regular guest
    # shutdown retires its clients, tunnel and per-seat tmux together.
    previous = remote("viewer", "cat /proc/sys/kernel/random/boot_id")
    print("Transitioning viewer to supervised startup", flush=True)
    remote("viewer", "sudo systemd-run --on-active=2s /usr/bin/systemctl reboot")
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        time.sleep(4)
        try:
            current = remote("viewer", "cat /proc/sys/kernel/random/boot_id", timeout=8)
            if current and current != previous:
                return
        except subprocess.SubprocessError:
            continue
    raise RuntimeError("Viewer did not return after migration")


def reconcile_ui(fresh=False):
    for role in ("kiosk", "left", "right", "viewer"):
        script = (
            ROOT
            / "modules/desktop"
            / ("viewer" if role == "viewer" else "target")
            / "refresh.sh"
        )
        if script.exists():
            result = remote(
                role,
                f"sudo bash /opt/stean/{script.relative_to(ROOT)} {role}"
                + (" --first-boot" if fresh and role == "viewer" else ""),
                timeout=120,
            )
            if role == "viewer" and "viewer-migration" in result.splitlines():
                restart_viewer()
            elif role == "viewer" and not fresh:
                # The enrollment marker lives in a root-only directory. Run
                # X11 checks as the desktop user and only the marker test as root.
                remote(
                    role,
                    "sudo test -e /var/lib/stean/managed-viewer && DISPLAY=:0 python3 /opt/stean/modules/desktop/viewer/input_seat.py --activate",
                )
    if PROFILE.get("host", {}).get("runtime") != "persistent":
        if not fresh:
            run("bash", ROOT / "modules/workloads/install-ui.sh")
        return
    run("bash", ROOT / "modules/workloads/install-ui.sh")
    version = digest(
        [
            ROOT / p
            for p in (
                "modules/desktop/workspace.py",
                "modules/hypervisor/guest.py",
                "modules/telemetry/fixtures/arcade.py",
                "modules/telemetry/fixtures/arcade-lock.json",
                "modules/telemetry/fixtures/tts/index.json",
                "modules/telemetry/mock_sites.py",
                "modules/telemetry/fixtures/spindle/index.json",
                "modules/telemetry/fixtures/mlabs/index.json",
                "modules/desktop/media/playback.py",
                "modules/desktop/media/objects.py",
                "modules/desktop/viewer/previews.py",
                "platform/ubuntu-media.json",
                "modules/desktop/media/guest_audio.py",
                "modules/desktop/media/acquire.py",
                "modules/desktop/media/speech.py",
                "modules/desktop/console.py",
                "modules/desktop/pad_input.py",
                "modules/desktop/viewer/controller_input.py",
                "modules/guide/guide_catalog.py",
                "modules/desktop/placement.py",
                "modules/workloads/install-ui.sh",
                "platform/capacity.py",
            )
        ]
        + [
            STATE / "cache/fixture-guide/fixtures.json",
            STATE / "cache/fixture-guide/stean-controller.pdf",
        ]
    )
    marker = STATE / "host-ui.sha256"
    if not marker.exists() or marker.read_text() != version:
        migrate_launcher()
        run("systemctl", "--user", "restart", "sdp-capacity", "sdp-workspace")
        publish(marker, version)
    else:
        run("systemctl", "--user", "start", "sdp-capacity", "sdp-workspace")


def playback_inputs(persistent):
    sys.path.insert(0, str(ROOT / "modules/desktop"))
    from media import acquire, speech, objects

    if persistent:
        objects.stage(STATE / "cache")
    acquire.audio(STATE / "cache", remote)
    audio_packages.stage(remote, STATE / "cache")
    # GPU music images and the live preview bucket belong to Strix.
    if persistent:
        speech.stage(STATE / "cache")


def launchers():
    for role in ("left", "right", "viewer"):
        remote(
            role,
            "sudo /opt/stean/modules/desktop/codex_cli.py --install-stean-launcher",
        )
    for guest in ROLES:
        ui_deps.install(guest, remote, STATE / "cache")


def main():
    os.umask(0o077)
    persistent = PROFILE.get("host", {}).get("runtime") == "persistent"
    fresh = sys.argv[1:] == ["--first-boot"]
    require(
        (persistent and len(sys.argv) == 1)
        or (not persistent and (fresh or sys.argv[1:] == ["--portable"])),
        "Select the enrolled runtime or the portable controller",
    )
    os.chdir(ROOT)
    print(json.dumps(qualify(), sort_keys=True), flush=True)
    with (STATE / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if fresh:
            require(
                not (STATE / "acceptance.json").exists()
                and (STATE / "installed-profile").read_text().strip() == PROFILE_PATH,
                "Do not re-enroll an existing graphical seat",
            )
            Images(STATE, PROFILE)
            playback_inputs(False)
            launchers()
            reconcile_ui(fresh=True)
            return
        baseline = receipt(STATE)
        from private_logs import restrict_retained

        restrict_retained(STATE, ROLES)
        original = fingerprint(ROOT)
        reconcile_guests(baseline)
        if (STATE / "installed-profile").read_text().strip() != PROFILE_PATH:
            publish(STATE / "installed-profile", PROFILE_PATH)
        install_package()
        playback_inputs(persistent)
        for role in ("left", "right"):
            remote(
                role, "sudo bash /opt/stean/modules/telemetry/source.sh --retire-timer"
            )
        reconcile_telemetry()
        reconcile_homarr()
        reconcile_runner_fixture_api()
        launchers()
        reconcile_ui()
        require(fingerprint(ROOT) == original, "Source changed during deployment")
        run("make", "verify")
        after = receipt(STATE)
        require(
            after["clusterUIDs"] == baseline["clusterUIDs"], "Cluster identity changed"
        )
        require(
            after["sourceSHA256"] == original, "Source does not match the new receipt"
        )
        if persistent:
            run(sys.executable, ROOT / "platform/launch_viewer.py", PROFILE_PATH)


if __name__ == "__main__":
    main()
