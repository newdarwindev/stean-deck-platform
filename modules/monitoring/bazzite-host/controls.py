"""Show click feedback and run the existing accepted-profile launcher."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path.home() / ".local/src/stean-deck-platform"
STATE = Path.home() / ".local/state/stean-deck-platform"
PROFILE = "profiles/bazzite.json"
FRONTEND = "stean-workstation-console.service"
SYSTEMCTL = "/usr/bin/systemctl"
ZENITY = "/usr/bin/zenity"
PYTHON = "/usr/bin/python3"


def readiness(root=ROOT, state=STATE, run=subprocess.run):
    """Read-only preflight; the launcher's own mandatory checks still run."""
    if not (root / "platform/launch_viewer.py").is_file() or not (root / PROFILE).is_file():
        return "The installed Bazzite checkout is missing."
    receipt = state / "acceptance.json"
    try:
        data = receipt.read_bytes()
    except FileNotFoundError:
        return "No accepted release receipt for this Deck."
    archive = state / "receipts" / (hashlib.sha256(data).hexdigest() + ".json")
    if not archive.is_file() or archive.read_bytes() != data:
        return "Release receipt does not match its archived copy."
    try:
        accepted = json.loads(data)
        source = accepted["sourceSHA256"]
        clusters = accepted["clusterUIDs"]
        if set(clusters) != {"left", "right"} or len(set(clusters.values())) != 2:
            return "Release receipt does not identify two distinct clusters."
    except (ValueError, KeyError, AttributeError, TypeError):
        return "Release receipt is malformed."
    fp = run([PYTHON, "-B", "platform/fingerprint.py"], cwd=root,
             capture_output=True, text=True, timeout=15)
    if fp.returncode:
        return "Could not fingerprint the installed Stean Deck checkout."
    if fp.stdout.strip() != source:
        return "Accepted receipt is for different Stean Deck source."
    installed = state / "installed-profile"
    if not installed.is_file() or installed.read_text().strip() != PROFILE:
        return "Installed profile does not match the Bazzite profile."
    return None


def launch(action, root=ROOT, run=subprocess.run):
    env = dict(os.environ, SDP_PROFILE=PROFILE)
    invoke = [PYTHON, "platform/launch_viewer.py", PROFILE]
    if action == "relaunch":
        consent = run([ZENITY, "--question", "--title=Relaunch Stean Deck",
                       "--text=Reopen the workstation window? Guest VMs keep running."])
        if consent.returncode:
            return "Relaunch cancelled. No changes."
        run(invoke, cwd=root, env=env, check=True)
        run([SYSTEMCTL, "--user", "stop", FRONTEND], check=True)
    run(invoke, cwd=root, env=env, check=True)
    return "Stean Deck workstation connected."


def status(directory, message):
    with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as f:
        print(message, file=f)
    os.replace(f.name, directory / "stean-bazzite-host-controls.status")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("launch", "relaunch", "check"))
    args = p.parse_args()
    if args.action == "check":
        blocker = readiness()
        print(blocker or "Read-only launch preflight passed.")
        raise SystemExit(1 if blocker else 0)

    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    verb = args.action.capitalize()

    def blocked(reason, stale=False):
        status(runtime, f"{verb} blocked: {reason}")
        detail = reason
        if stale:
            detail += "\n\nRun the approved Bazzite qualification on the exact installed source to produce a new receipt. No guest was started or restarted."
        subprocess.run([ZENITY, "--error", f"--title={verb} Stean Deck",
                        f"--text={detail}"], check=False)

    try:
        with (runtime / "stean-bazzite-host-controls.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                status(runtime, "A Stean Deck launch action is already in progress.")
                return
            status(runtime, f"{verb}: checking the Bazzite release…")
            reason = readiness()
            if reason:
                blocked(reason, stale=reason.startswith("Accepted receipt is for different"))
                return
            status(runtime, f"{verb}: opening the workstation…")
            status(runtime, launch(args.action))
    except subprocess.TimeoutExpired:
        blocked("The source fingerprint check timed out.")
    except subprocess.CalledProcessError as error:
        action = Path(error.cmd[0]).name
        detail = ("The previous workstation window could not be closed."
                  if action == "systemctl" else
                  f"The protected workstation launcher returned exit {error.returncode}.")
        blocked(detail)
    except OSError:
        status(runtime, f"{verb} blocked: a required local file or dialog is unavailable.")


if __name__ == "__main__":
    main()
