"""Inspect deployed application layers, offline dependencies and live KVM topology."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import audio_packages
from images import Images, ROOT
import ui_deps


def validate_chain(state, role, spec, base, chain, args):
    disk = state / role / "root.qcow2"
    factory = state / ("factory-" + spec["os"]) / "base.qcow2"
    sources = [disk, factory, state / "cache" / base]
    if (
        [Path(row["filename"]) for row in chain] != sources
        or any(item["format"] != "qcow2" for item in chain)
        or any(path.is_symlink() or not path.is_file() for path in sources)
        or chain[0]["virtual-size"] != spec["disk"] * 1024**3
        or chain[1]["virtual-size"] != (32 if spec["os"] == "kali" else 16) * 1024**3
    ):
        raise ValueError(f"{role} overlay or backing chain mismatch")

    def values(key):
        return [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == key]

    if (
        "-enable-kvm" not in args
        or values("-smp") != [str(spec["cpu"])]
        or values("-m") != [str(spec["ram"])]
        or values("-name") != ["sdp-" + role]
        or values("-drive")
        != [
            f"file={disk},if=virtio,format=qcow2,discard=unmap",
            f"file={state / role / 'seed.iso'},media=cdrom,readonly=on",
        ]
        or values("-netdev")
        != [
            f"user,id=ctl,restrict=on,hostfwd=tcp:127.0.0.1:{spec['ssh']}-:22",
            f"stream,id=private,server=off,addr.type=unix,addr.path={state}/l2.sock,reconnect-ms=1000",
        ]
    ):
        raise ValueError(f"{role} running KVM configuration differs from profile")


def live_host(state, role, spec, media):
    pid = int(
        subprocess.check_output(
            ["systemctl", "--user", "show", "-p", "MainPID", "--value", "sdp-" + role]
        )
    )
    args = Path(f"/proc/{pid}/cmdline").read_bytes().decode().split("\0")
    chain = json.loads(
        subprocess.check_output(
            [
                "qemu-img",
                "info",
                "-U",
                "--output=json",
                "--backing-chain",
                state / role / "root.qcow2",
            ],
            timeout=15,
        )
    )
    base = media["ubuntu"]["sha256"] if spec["os"] == "ubuntu" else "kali-cloud.qcow2"
    validate_chain(state, role, spec, base, chain, args)


def verify_tools(state, remote, media):
    import base64

    # Hash only immutable source downloads. Never read a live disk as a backup.
    for name, pin in media.items():
        with (state / "cache" / pin["sha256"]).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != pin["sha256"]:
                raise ValueError(f"Unexpected {name} cloud download")
    checks = {"left": {}, "right": {}}
    for name, spec in json.loads(
        (ROOT / "platform/desktop-tools.json").read_bytes()
    ).items():
        path = state / "cache" / (name + ".tgz")
        with path.open("rb") as stream:
            if "sha512" in spec:
                match = (
                    base64.b64encode(
                        hashlib.file_digest(stream, "sha512").digest()
                    ).decode()
                    == spec["sha512"]
                )
            else:
                match = (
                    hashlib.file_digest(stream, "sha256").hexdigest() == spec["sha256"]
                )
        if not match:
            raise ValueError("Invalid tool archive " + name)
        with tarfile.open(path) as archive:
            if "members" in spec:
                for member in spec["members"]:
                    dest = "/opt/stean/langfuse-marketplace/plugins/tracing/" + member
                    with archive.extractfile("package/" + member) as source:
                        digest = hashlib.file_digest(source, "sha256").hexdigest()
                    for records in checks.values():
                        records[dest] = digest
            else:
                (item,) = [
                    m
                    for m in archive
                    if m.isfile() and Path(m.name).name == spec["member"]
                ]
                with archive.extractfile(item) as source:
                    digest = hashlib.file_digest(source, "sha256").hexdigest()
                dest = (
                    "/usr/local/libexec/stean/codex"
                    if name == "codex"
                    else "/usr/local/bin/" + name
                )
                for role, records in checks.items():
                    if role == "right" or name != "lazydocker":
                        records[dest] = digest
    for role, records in checks.items():
        lines = "".join(f"{digest}  {name}\n" for name, digest in records.items())
        remote(role, "sudo -n sha256sum --check --strict --quiet", lines.encode())
    print(
        "Both cloud image downloads and every pinned CLI and tracing file verified.",
        flush=True,
    )


def verify(state, profile, remote, deep=False):
    images = Images(state, profile)
    media = json.loads((ROOT / "platform/media.json").read_bytes())
    if deep:
        images.describe()
        verify_tools(state, remote, media)
    report = {}
    for role, spec in profile["roles"].items():
        live_host(state, role, spec, media)
        row = images.check(role, remote)
        remote(
            role,
            f"""test "$(hostname -s)" = {role}
. /etc/os-release
test "$ID" = {spec["os"]}
test "$(getconf _NPROCESSORS_ONLN)" = {spec["cpu"]}
ip -4 addr show dev lab0 | grep -Fq 'inet {spec["ip"]}/'
{ui_deps.probe_command(role)}""",
        )
        if role != "kiosk":
            remote(
                role,
                'test "$(readlink /usr/local/bin/codex)" = /opt/stean/modules/desktop/codex_cli.py',
            )
            mixer = remote(
                role,
                f"sudo -n python3 -B /opt/stean/platform/audio_packages.py {role} --check",
            )
            if mixer != audio_packages.version(role):
                raise ValueError(f"Incomplete audio layer on {role}")
            row["mixer"] = mixer
        if role in ("left", "right"):
            remote(
                role,
                """systemctl is-active --quiet xrdp-sesman
grep -qx KillDisconnected=false /etc/xrdp/sesman.ini
grep -qx DisconnectedTimeLimit=0 /etc/xrdp/sesman.ini
test "$(sudo -Hu operator tmux -N -L stean-shell list-keys -T root | grep -c '/desktop/target/pad.py')" = 10""",
            )
            if deep:
                for key in ("fixture_pad", "statusline"):
                    print(
                        role,
                        remote(
                            role,
                            f"sudo -Hu operator python3 -B /opt/stean/modules/monitoring/{key}.py --check",
                        ),
                    )
        row.update(
            sha256=images.layers[role]["sha256"],
            cpu=spec["cpu"],
            ramMiB=spec["ram"],
            diskGiB=spec["disk"],
        )
        report[role] = row
    return dict(
        manifestSHA256=images.digest,
        edition=images.edition,
        sequences=images.sequences,
        roles=report,
    )


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "modules/hypervisor"))
    from guest import STATE, PROFILE, PROFILE_PATH
    from refresh import remote
    from qualify import receipt

    os.umask(0o077)
    if (STATE / "installed-profile").read_text().strip() != PROFILE_PATH:
        sys.exit("Select the existing workstation profile")
    with (STATE / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["--build"]:
            Images(STATE, PROFILE, build=True).describe()
        elif sys.argv[1:] == ["--verify"]:
            report = verify(STATE, PROFILE, remote, deep=True)
            if receipt(STATE).get("workstationImages") != report:
                sys.exit("Live images do not match the archived acceptance receipt")
            print("All four live roles match the accepted image manifest.")
        else:
            sys.exit("Use make images or make verify-images on the controller")
