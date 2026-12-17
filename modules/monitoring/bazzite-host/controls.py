"""Run the established launch gate; restart only its frontend after consent."""
import argparse
import fcntl
import os
from pathlib import Path
import subprocess

ROOT = Path.home() / ".local/src/stean-deck-platform"
PROFILE = "profiles/bazzite.json"
FRONTEND = "stean-workstation-console.service"
SYSTEMCTL = "/usr/bin/systemctl"
ZENITY = "/usr/bin/zenity"


def launch(action, root=ROOT, run=subprocess.run):
    env = dict(os.environ, SDP_PROFILE=PROFILE)
    invoke = ["/usr/bin/python3", "platform/launch_viewer.py", PROFILE]
    if action == "relaunch":
        consent = run([ZENITY, "--question", "--title=Relaunch Stean Deck",
                       "--text=Reopen the Stean Deck workstation window? Guest VMs will keep running."])
        if consent.returncode:
            return
        # Validate before interrupting even the existing viewer. The ordinary launcher
        # is idempotent when its single frontend is already attached.
        run(invoke, cwd=root, env=env, check=True)
        run([SYSTEMCTL, "--user", "stop", FRONTEND], check=True)
    run(invoke, cwd=root, env=env, check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("launch", "relaunch"))
    args = p.parse_args()
    try:
        if (ROOT / "platform/launch_viewer.py").is_file() and (ROOT / PROFILE).is_file():
            runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
            with (runtime / "stean-bazzite-host-controls.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return
                launch(args.action)
        else:
            raise FileNotFoundError("The installed Bazzite checkout was not found.")
    except (OSError, subprocess.CalledProcessError):
        subprocess.run([ZENITY, "--error", "--title=Stean Deck not launched",
                        "--text=The existing Stean Deck launcher refused or failed. Check the installed-profile and release acceptance with the operator. No guest restart was requested."])


if __name__ == "__main__":
    main()
