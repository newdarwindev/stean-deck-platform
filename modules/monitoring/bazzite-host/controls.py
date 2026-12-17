"""Show click feedback and run the existing accepted-profile launcher."""
import argparse
import fcntl
import hashlib
import json
import os
import re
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


def acceptance_candidate(root=ROOT, state=STATE, run=subprocess.run):
    """Fail closed on an unexpected host, checkout, headroom, or active fixture."""
    if "ID=bazzite" not in Path("/etc/os-release").read_text().splitlines():
        raise ValueError("Not the physical Bazzite host.")
    env = dict(os.environ, SDP_PROFILE=PROFILE, PYTHONDONTWRITEBYTECODE="1")
    def probe(command):
        result = run(command, cwd=root, env=env, capture_output=True,
                     text=True, check=True, timeout=20)
        return result.stdout.strip()

    if probe(["/usr/bin/git", "status", "--porcelain"]):
        raise ValueError("The installed Stean Deck checkout has local changes.")
    head = probe(["/usr/bin/git", "rev-parse", "HEAD"])
    source = probe([PYTHON, "-B", "platform/fingerprint.py"])
    if not re.fullmatch("[a-f0-9]{40}", head) or not re.fullmatch("[a-f0-9]{64}", source):
        raise ValueError("The checkout revision could not be verified.")
    if (state / "installed-profile").read_text().strip() != PROFILE:
        raise ValueError("The installed profile is not Bazzite.")
    available = re.search(r"(?m)^MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
    if not available or int(available[1]) < 1024**2:
        raise ValueError("Host needs at least 1 GiB available for the live checks.")
    from shutil import disk_usage
    if disk_usage(state).free < 2 * 1024**3:
        raise ValueError("Deck state volume needs at least 2 GiB free for live checks.")
    fixture = """
import json, subprocess, sys
sys.path.insert(0, "modules/hypervisor")
from guest import PROFILE, ssh_command
cmd = "awk /MemAvailable/{print} /proc/meminfo; sudo -n -u operator python3 /opt/stean/modules/runner/view.py --json"
r = subprocess.check_output(ssh_command(PROFILE["roles"]["right"]["ssh"], cmd), text=True, timeout=12)
free, report = r.splitlines()
assert free.startswith("MemAvailable:")
print(json.dumps({"mib":int(free.split()[1])//1024,"slots":[s.get("state") for s in json.loads(report)]}))
"""
    right = json.loads(probe([PYTHON, "-B", "-c", fixture]))
    if right["mib"] < 512:
        raise ValueError("Right guest needs at least 512 MiB available for the nested fixture.")
    if not right["slots"] or set(right["slots"]) - {"idle", "completed"}:
        raise ValueError("The existing right-guest runner fixture is not idle.")
    return head, source


def acceptance_failure(log, returncode):
    """Display only recognized operational reasons, never raw private log text."""
    reasons = {
        "left overlay or backing chain mismatch": "Left disk chain failed verification",
        "right overlay or backing chain mismatch": "Right disk chain failed verification",
        "viewer overlay or backing chain mismatch": "Viewer disk chain failed verification",
        "kiosk overlay or backing chain mismatch": "Kiosk disk chain failed verification",
        "Guide is stale or damaged. Run make target on the controller.": "Guide does not match the installed source",
        "Local dashboard panes did not open on workspace 4": "Guest desktop panes failed verification",
        "Image cache differs from the committed inputs. Rebuild the layers.": "Image cache does not match the installed source",
    }
    try:
        with (log / "verify.log").open("rb") as file:
            file.seek(max(0, os.fstat(file.fileno()).st_size - 8192))
            recent = file.read(8192).decode(errors="replace").splitlines()
    except OSError:
        recent = ()
    for line in reversed(recent):
        match = re.fullmatch(r"(?:ValueError|AssertionError): (.+)", line)
        if match and match[1] in reasons:
            return f"Acceptance blocked: {reasons[match[1]]} · {log.name}"
    return f"Acceptance failed ({returncode}) · {log.name}"



def run_acceptance(runtime, root=ROOT, state=STATE, run=subprocess.run):
    try:
        with (state / "deploy.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return "Acceptance blocked: an existing deployment is active."
            status(runtime, "Acceptance: checking source, disk, memory and fixture slots…")
            head, source = acceptance_candidate(root, state, run)
            answer = run([ZENITY, "--question", "--title=Run Stean Deck acceptance",
                          f"--text=Verify checkout {head[:10]} live? This exercises desktop and telemetry checks, starts disposable nested test VMs and restarts their dedicated runner. It does not reboot or rebuild the Deck guests."],
                         check=False)
            if answer.returncode:
                return "Acceptance cancelled. No checks were started."
            if acceptance_candidate(root, state, run) != (head, source):
                return "Acceptance blocked: checkout changed after confirmation."
            log = Path(tempfile.mkdtemp(prefix="acceptance-run-", dir=state))
            status(runtime, f"Acceptance running • {log.name}")
            with (log / "verify.log").open("wb") as output:
                check = run(["/usr/bin/make", "verify"], cwd=root,
                            env=dict(os.environ, SDP_PROFILE=PROFILE, PYTHONDONTWRITEBYTECODE="1"),
                            stdout=output, stderr=subprocess.STDOUT, check=False)
            (log / "exit-status").write_text(f"{check.returncode}\n")
            if check.returncode:
                return acceptance_failure(log, check.returncode)
            blocker = readiness(root, state, run)
            if blocker:
                return f"Acceptance not confirmed: {blocker}"
            return f"Acceptance passed for {head[:10]} • receipt verified."
    except ValueError as error:
        return f"Acceptance blocked: {error}"
    except (OSError, subprocess.SubprocessError):
        return "Acceptance blocked: local tools or fixture preflight unavailable."


def status(directory, message):
    with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as f:
        print(message, file=f)
    os.replace(f.name, directory / "stean-bazzite-host-controls.status")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("launch", "relaunch", "accept", "check"))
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
        subprocess.Popen([ZENITY, "--error", f"--title={verb} Stean Deck",
                          f"--text={detail}"], stdin=subprocess.DEVNULL, close_fds=True)

    try:
        with (runtime / "stean-bazzite-host-controls.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                status(runtime, "A Stean Deck launch action is already in progress.")
                return
            if args.action == "accept":
                status(runtime, run_acceptance(runtime))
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
