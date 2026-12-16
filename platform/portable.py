"""Choose a new portable install or an in-place update before touching guest state."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from fingerprint import fingerprint
from qualify import check_profile, require
from lab_profile import load_profile


def mode(state, current, requested):
    require(
        requested.get("host", {}).get("os", "bazzite") == "bazzite",
        "Portable deployment requires a Bazzite profile",
    )
    require(
        not state.is_symlink() and not current.is_symlink(), "Unexpected portable path"
    )
    accepted = state / "acceptance.json"
    profile = state / "installed-profile"
    disks = [state / role / "root.qcow2" for role in requested["roles"]]
    if not accepted.exists():
        require(
            not profile.exists()
            and not any(p.exists() or p.is_symlink() for p in disks),
            "Unaccepted guest state found. Preserve the images and resume the interrupted stage.",
        )
        return "fresh"
    require(
        profile.is_file()
        and not accepted.is_symlink()
        and all(p.is_file() and not p.is_symlink() for p in disks),
        "Existing workstation is incomplete. Keep all disks in place.",
    )
    previous = Path(profile.read_text().strip())
    require(
        previous.parent == Path("profiles") and previous.suffix == ".json",
        "Invalid installed profile",
    )
    check_profile(load_profile(current / previous), requested)
    report = json.loads(accepted.read_bytes())
    require(
        set(report["clusterUIDs"]) == {"left", "right"}
        and len(set(report["clusterUIDs"].values())) == 2,
        "Distinct accepted clusters required",
    )
    if not (current / ".git").is_dir():
        require(
            fingerprint(current) == report["sourceSHA256"],
            "Preserve local changes in the existing portable source first",
        )
    return "refresh"


def install_source(incoming, current, state, profile):
    action = mode(state, current, load_profile(incoming / profile))
    if (current / ".git").is_dir():

        def git(*args):
            return subprocess.check_output(
                ["git", "-C", current, *args], text=True
            ).strip()

        require(
            not git("status", "--porcelain"),
            "Commit local changes on the portable host first",
        )
        git("fetch", "--no-tags", str(incoming), "HEAD")
        git("merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD")
        git("merge", "--ff-only", "FETCH_HEAD")
    elif current.exists():
        # Older Bazzite controllers sent a tar tree. Retain the entire tree.
        require(
            action == "refresh", "Existing source directory is not a managed checkout"
        )
        backup = current.with_name(current.name + ".before-managed-viewer")
        require(
            not backup.exists() and not backup.is_symlink(),
            "Keep the existing source backup",
        )
        current.rename(backup)
        try:
            incoming.rename(current)
        except OSError:
            backup.rename(current)
            raise
    else:
        incoming.rename(current)
    (state / "cache").mkdir(mode=0o700, parents=True, exist_ok=True)
    if action == "refresh":
        # Early installations predate the receipt archive. Retain the original.
        data = (state / "acceptance.json").read_bytes()
        history = state / "receipts"
        history.mkdir(mode=0o700, exist_ok=True)
        record = history / (hashlib.sha256(data).hexdigest() + ".json")
        if not record.exists():
            with record.open("xb") as stream:
                stream.write(data)
        require(record.read_bytes() == data, "An archived receipt differs")
    return action


if __name__ == "__main__":
    from installation import settings
    from guest import ROOT, STATE, PROFILE_PATH

    os.umask(0o077)
    if (
        settings.get("mount")
        or "ID=bazzite" not in Path("/etc/os-release").read_text().splitlines()
        or STATE != Path.home() / ".local/state/stean-deck-platform"
    ):
        sys.exit("Use the portable Bazzite installation directory")
    print(
        install_source(
            ROOT, Path.home() / ".local/src/stean-deck-platform", STATE, PROFILE_PATH
        )
    )
