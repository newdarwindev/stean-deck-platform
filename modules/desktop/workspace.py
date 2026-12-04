"""Open one workstation after the host's fifteen-minute boot grace period."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def remaining_delay(uptime):
    return max(0, 900 - uptime)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def main():
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    with (runtime / "stean-workspace.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        time.sleep(remaining_delay(float(Path("/proc/uptime").read_text().split()[0])))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
        from guest import STATE
        while not (STATE / "viewer/display.sock").is_socket():
            time.sleep(5)
        names = output("xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_names").splitlines()[2:]
        names = [name for name in names if name]
        if "Stean Deck" not in names:
            names.append("Stean Deck")
            command = ["xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_names"]
            for name in names:
                command += ["-t", "string", "-s", name]
            subprocess.run(command, check=True)
            subprocess.run(["xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_count", "-s", str(len(names))], check=True)
        index = names.index("Stean Deck")
        evidence = STATE / "workspace-events.jsonl"
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        def record(event):
            with evidence.open("a") as stream:
                stream.write(json.dumps({
                    "event": event,
                    "at": datetime.now(timezone.utc).isoformat(),
                    "bootID": boot_id,
                    "uptime": float(Path("/proc/uptime").read_text().split()[0]),
                    "workspace": index,
                }) + "\n")
        record("workspace-ready")
        while True:
            process = subprocess.Popen(["/usr/bin/python3", str(Path(__file__).with_name("console.py"))])
            mapped = False
            while process.poll() is None:
                for line in output("wmctrl", "-l").splitlines():
                    if "Stean Deck · Workstation" in line:
                        window = line.split()[0]
                        subprocess.run(["wmctrl", "-ir", window, "-t", str(index)], check=True)
                        subprocess.run(["wmctrl", "-ir", window, "-b", "add,maximized_vert,maximized_horz"], check=True)
                        if not mapped:
                            record("viewer-mapped")
                            mapped = True
                time.sleep(2)
            time.sleep(10)


if __name__ == "__main__":
    main()
