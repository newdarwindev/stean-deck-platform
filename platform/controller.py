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
    run(
        [
            *ssh,
            f"set -eu; cd {PERSISTENT}; SDP_PROFILE={profile} python3 platform/fixture_guide.py --receive",
        ],
        input=documents,
    )
    with ui_packages.bundle() as payload:
        run(
            [
                *ssh,
                f"set -eu; cd {PERSISTENT}; SDP_PROFILE={profile} python3 platform/ui_packages.py --receive",
            ],
            stdin=payload,
        )
    fallback = ui_packages.reference_fonts()
    directory = Path(os.environ.get("SDP_FONT_DIR", Path.home() / "Library/Fonts"))
    for name, digest in json.loads((ROOT / "platform/fonts.json").read_text()).items():
        font = fallback.get(name, directory / name)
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
cd {PERSISTENT}
umask 077
state=$(python3 modules/hypervisor/installation.py --get SDP_STATE)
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


def main(action):
    target = os.environ.get("TARGET_HOST", "bazzite")
    profile, platform = selection(target, os.environ.get("SDP_PROFILE"))
    if (
        action in {"verify-input", "verify-displays", "verify-cost"}
        and platform != "kali"
    ):
        raise ValueError("The selected gate requires the retained Strix workstation")
    ssh = [*SSH, target]
    actual = output(*ssh, "set -eu; . /etc/os-release; printf '%s' \"$ID\"")
    if actual != platform:
        raise ValueError(f"{target} reports {actual}, profile expects {platform}")
    if action == "target":
        if platform == "bazzite":
            run(["bash", "platform/bootstrap-bazzite.sh"])
            return
        synchronize(ssh, profile)
    directory = PERSISTENT if platform == "kali" else PORTABLE
    script = {
        "target": "python3 platform/refresh.py",
        "images": "python3 platform/image_gate.py --build",
        "verify-images": "python3 platform/image_gate.py --verify",
        "launch": "python3 platform/launch_viewer.py",
        "verify-cost": "python3 tests/mock_check.py --interactive",
        "simulate-codex": "python3 tests/mock_check.py",
        "verify": "make verify",
        "verify-displays": "python3 tests/display_check.py",
        "verify-input": "python3 tests/input_check.py",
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
