"""Controller entry points. Send only a committed tree to a retained Kali host."""

import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/hypervisor"), str(ROOT / "platform")]
from lab_profile import load_profile
from fingerprint import fingerprint
import ui_packages
import fixture_guide

SSH = [
    "ssh",
    "-T",
    "-o",
    "BatchMode=yes",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "ConnectTimeout=12",
    "-o",
    "ServerAliveInterval=15",
    "-o",
    "ServerAliveCountMax=4",
]
PERSISTENT = "Projects/stean-deck-platform"
PORTABLE = ".local/src/stean-deck-platform"


def selection(target, requested):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", target):
        raise ValueError("Invalid SSH alias")
    profile = requested or (
        "profiles/strix.json" if target == "strix" else "profiles/bazzite.json"
    )
    if not re.fullmatch(r"profiles/[a-zA-Z0-9_-]+\.json", profile):
        raise ValueError("Invalid Stean profile")
    platform = load_profile(ROOT / profile).get("host", {}).get("os", "bazzite")
    if target in ("bazzite", "strix") and (target == "strix") != (platform == "kali"):
        raise ValueError("Profile and target disagree")
    return profile, platform


def run(args, **kwargs):
    subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def synchronize(ssh, profile):
    if output("git", "status", "--porcelain"):
        raise ValueError(
            "Commit the controller changes before updating the persistent installation"
        )
    rev = output("git", "rev-parse", "HEAD")
    documents = fixture_guide.payload(fingerprint(ROOT))
    # Do not reset or rsync over a working tree. Stage a clean, committed copy
    # on the registered data volume, qualify it, then fast-forward only.
    command = f"""set -eu
umask 077
cd {PERSISTENT}
test "$(git branch --show-current)" = kali-persistent-deployment
test -z "$(git status --porcelain)"
python3 modules/hypervisor/installation.py
tmpdir=$(python3 modules/hypervisor/installation.py --get TMPDIR)
test -n "$tmpdir" && test -d "$tmpdir" || exit 1
stage=$(mktemp -d "$tmpdir/stean-sync.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cat > "$stage/source.bundle"
git bundle verify "$stage/source.bundle" >/dev/null
git fetch --no-tags "$stage/source.bundle" HEAD
test "$(git rev-parse FETCH_HEAD)" = {rev}
git merge-base --is-ancestor HEAD {rev}
git archive {rev} | tar -xf - -C "$stage"
export SDP_PROFILE={profile}
python3 "$stage/platform/qualify.py"
test -z "$(git status --porcelain)"
git merge --ff-only {rev}
test "$(git rev-parse HEAD)" = {rev}
test "$(python3 platform/fingerprint.py)" = {fingerprint(ROOT)}
"""
    with tempfile.TemporaryFile() as bundle:
        run(["git", "bundle", "create", "-", "HEAD"], stdout=bundle)
        bundle.seek(0)
        run([*ssh, command], stdin=bundle)
    stage_assets(ssh, profile, PERSISTENT, documents)


def stage_assets(ssh, profile, directory, documents, approved=None):
    run(
        [
            *ssh,
            f"set -eu; cd {directory}; SDP_PROFILE={profile} python3 platform/fixture_guide.py --receive",
        ],
        input=documents,
    )
    with ui_packages.bundle(approved) as payload:
        run(
            [
                *ssh,
                f"set -eu; cd {directory}; SDP_PROFILE={profile} python3 platform/ui_packages.py --receive",
            ],
            stdin=payload,
        )
    fallback = ui_packages.reference_fonts()
    font_dir = Path(os.environ.get("SDP_FONT_DIR", Path.home() / "Library/Fonts"))
    for name, digest in json.loads((ROOT / "platform/fonts.json").read_text()).items():
        font = fallback.get(name, font_dir / name)
        if font.is_file():
            import hashlib

            if hashlib.sha256(font.read_bytes()).hexdigest() != digest:
                print(
                    f"Skipping unpinned font {name}, using installed fallback",
                    file=sys.stderr,
                )
                continue
            with font.open("rb") as stream:
                run(
                    [
                        *ssh,
                        f"""set -eu
cd {directory}
umask 077
state=$(python3 modules/hypervisor/installation.py --get SDP_STATE)
if test -z "$state"; then state="$HOME/.local/state/stean-deck-platform"; fi
test -n "$state" && test -d "$state/cache"
cd "$state/cache"
file=$(mktemp .font.XXXXXXXX)
trap 'rm -f -- "$file"' EXIT
cat >"$file"
echo "{digest}  $file" | sha256sum --check --status
mv -f "$file" {shlex.quote(name)}""",
                    ],
                    stdin=stream,
                )


def portable_ui():
    """Cache only the hash-locked Observe and Agents programs outside the repo."""
    if "SDP_PORTABLE_UI" in os.environ:
        base = Path(os.environ["SDP_PORTABLE_UI"])
    else:
        base = ui_packages.cache_root(
            Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
            / "stean-deck-platform/portable"
        )
        if not all(
            (base / name).is_file() for name in ui_packages.files_for(installed=True)
        ):
            with tempfile.TemporaryFile() as stream:
                run(
                    [
                        *SSH,
                        "strix",
                        f"cd {PERSISTENT} && python3 -B platform/ui_packages.py --export-installed",
                    ],
                    stdout=stream,
                )
                stream.seek(0)
                ui_packages.receive(stream, base, ui_packages.files_for(installed=True))
    ui_packages.installed_sources(base)
    return base


def portable(ssh, profile):
    if output("git", "status", "--porcelain"):
        raise ValueError(
            "Commit controller changes before building the portable images"
        )
    rev = output("git", "rev-parse", "HEAD")
    source = fingerprint(ROOT)
    approved = portable_ui()
    documents = fixture_guide.payload(source, target="bazzite")
    command = f"""set -eu
umask 077
test -c /dev/kvm && test -w /dev/kvm
mkdir -p "$HOME/.local/src"
stage=$(mktemp -d "$HOME/.local/src/.stean-sync.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cat >"$stage/source.bundle"
git init -q "$stage/incoming"
cd "$stage/incoming"
git bundle verify "$stage/source.bundle" >&2
git fetch -q --no-tags "$stage/source.bundle" HEAD
test "$(git rev-parse FETCH_HEAD)" = {rev}
git -c advice.detachedHead=false checkout -q --detach FETCH_HEAD
test "$(python3 platform/fingerprint.py)" = {source}
export SDP_PROFILE={profile}
python3 platform/qualify.py >&2
python3 platform/portable.py
"""
    with tempfile.TemporaryFile() as bundle:
        run(["git", "bundle", "create", "-", "HEAD"], stdout=bundle)
        bundle.seek(0)
        mode = subprocess.check_output([*ssh, command], stdin=bundle, text=True).strip()
    if mode not in ("fresh", "refresh"):
        raise ValueError("Portable host did not choose a safe deployment path")
    stage_assets(ssh, profile, PORTABLE, documents, approved)
    if mode == "refresh":
        return "python3 platform/refresh.py --portable"
    local = Path(os.environ.get("SDP_BUILD_STATE", ROOT / ".state/controller"))
    run(
        [
            sys.executable,
            "modules/workloads/render.py",
            local / "input",
            local / "manifests",
        ]
    )
    run(
        [
            "rsync",
            "-a",
            "-e",
            shlex.join(ssh[:-1]),
            str(local / "manifests") + "/",
            ssh[-1] + ":.local/state/stean-deck-platform/manifests/",
        ]
    )
    return "make deploy"


def main(action):
    target = os.environ.get("TARGET_HOST", "bazzite")
    profile, platform = selection(target, os.environ.get("SDP_PROFILE"))
    if (
        action in {"verify-input", "verify-displays", "verify-cost", "verify-recovery"}
        and platform != "kali"
    ):
        raise ValueError("The selected gate requires the retained Strix workstation")
    ssh = [*SSH, target]
    actual = output(*ssh, "set -eu; . /etc/os-release; printf '%s' \"$ID\"")
    if actual != platform:
        raise ValueError(f"{target} reports {actual}, profile expects {platform}")
    deployment = "python3 platform/refresh.py"
    if action == "target":
        if platform == "bazzite":
            deployment = portable(ssh, profile)
        else:
            synchronize(ssh, profile)
    directory = PERSISTENT if platform == "kali" else PORTABLE
    script = {
        "target": deployment,
        "images": "python3 platform/image_gate.py --build",
        "verify-images": "python3 platform/image_gate.py --verify",
        "launch": "python3 platform/launch_viewer.py",
        "verify-cost": "python3 tests/mock_check.py --interactive",
        "simulate-codex": "python3 tests/mock_check.py",
        "verify": "make verify",
        "verify-displays": "python3 tests/display_check.py",
        "verify-input": "python3 tests/input_check.py",
        "verify-recovery": "python3 tests/recovery_check.py",
        "qualify": "python3 platform/qualify.py",
    }[action]
    check = f'test "$(python3 platform/fingerprint.py)" = {fingerprint(ROOT)} || {{ echo "Source differs. Run make target." >&2; exit 1; }}'
    if action == "launch":
        script += " " + profile
    run(
        [
            *ssh,
            f"set -eu; umask 077; cd {directory}; export SDP_PROFILE={profile}; {check}; {script}",
        ]
    )


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(f"Controller stage {sys.argv[1]} failed (exit {error.returncode})")
