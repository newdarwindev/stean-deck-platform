"""Open one workstation after the host's fifteen-minute boot grace period."""

from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def remaining_delay(uptime, grace=900):
    return max(0, grace - uptime)


def sizing_allowed(runtime):
    # A killed client releases its advisory lock even when its marker remains.
    with (runtime / "stean-display-test.lock").open("a") as marker:
        try:
            fcntl.flock(marker, fcntl.LOCK_SH | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False


def output(*args):
    return subprocess.check_output(args, text=True, timeout=5).strip()


def focus():
    desktop = next(
        line.split()[0]
        for line in output("wmctrl", "-d").splitlines()
        if line.split()[1] == "*"
    )
    return [
        desktop,
        output("xprop", "-root", "_NET_ACTIVE_WINDOW").split("#")[-1].strip(),
    ]


def main():
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    with (runtime / "stean-workspace.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
        from guest import STATE, PROFILE, ssh

        from private_logs import EVENT_LIMIT, prepare

        os.umask(0o077)
        host = PROFILE["host"]
        time.sleep(
            remaining_delay(
                float(Path("/proc/uptime").read_text().split()[0]),
                host["bootGraceSeconds"],
            )
        )
        while not (STATE / "viewer/display.sock").is_socket():
            time.sleep(5)
        # The fourth host workspace is the deployment contract, including renamed workspaces.
        index = host["workspace"]
        count = int(
            output("xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_count")
        )
        if count <= index:
            subprocess.run(["wmctrl", "-n", str(index + 1)], check=True)
        evidence = STATE / "workspace-events.jsonl"
        prepare(evidence, EVENT_LIMIT)
        boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()

        def record(event, **details):
            with evidence.open("a") as stream:
                stream.write(
                    json.dumps(
                        {
                            "event": event,
                            "at": datetime.now(timezone.utc).isoformat(),
                            "bootID": boot_id,
                            "uptime": float(
                                Path("/proc/uptime").read_text().split()[0]
                            ),
                            "workspace": index,
                            **details,
                        }
                    )
                    + "\n"
                )

        record("workspace-ready")
        if host.get("runtime") == "persistent":
            from media import playback, objects

            previews = (
                objects.start(runtime, STATE, PROFILE)
                if host.get("os") == "kali"
                else None
            )
            playback.start(runtime, STATE, PROFILE, previews)
        while True:
            if not (STATE / "viewer/display.sock").is_socket():
                time.sleep(3)
                continue
            before = focus()
            process = subprocess.Popen(
                [
                    "/usr/bin/python3",
                    str(Path(__file__).with_name("console.py")),
                    *(["--shared"] if host.get("runtime") == "persistent" else []),
                ]
            )
            mapped = False
            last_size = None
            checked = 0
            while process.poll() is None:
                for line in output("wmctrl", "-lG").splitlines():
                    if line.endswith("Stean Deck · Workstation"):
                        window = line.split()[0]
                        if not mapped:
                            if int(line.split()[1]) != index:
                                subprocess.run(
                                    ["wmctrl", "-ir", window, "-t", str(index)],
                                    check=True,
                                )
                                continue
                            state = output("xprop", "-id", window, "_NET_WM_STATE")
                            if "_NET_WM_STATE_FULLSCREEN" not in state:
                                subprocess.run(
                                    ["wmctrl", "-ir", window, "-b", "add,fullscreen"],
                                    check=True,
                                )
                                continue
                        # A hidden host workspace may not deliver a GTK size-allocate event.
                        width, height = map(int, line.split()[4:6])
                        if (
                            mapped
                            and sizing_allowed(runtime)
                            and (
                                (width, height) != last_size
                                or time.monotonic() - checked >= 30
                            )
                        ):
                            try:
                                ssh(
                                    PROFILE["roles"]["viewer"]["ssh"],
                                    f"DISPLAY=:0 python3 /opt/stean/modules/desktop/viewer/resize.py {width} {height}",
                                    timeout=8,
                                )
                                last_size = width, height
                                checked = time.monotonic()
                            except (OSError, subprocess.SubprocessError):
                                pass
                        if not mapped:
                            record(
                                "viewer-mapped", focusBefore=before, focusAfter=focus()
                            )
                            if (
                                STATE / "next-boot-verification.json"
                            ).is_file() and not (
                                STATE / "next-boot-result.json"
                            ).exists():
                                prepare(STATE / "boot-verification.log", EVENT_LIMIT)
                                with (STATE / "boot-verification.log").open(
                                    "ab"
                                ) as log:
                                    subprocess.Popen(
                                        [
                                            sys.executable,
                                            str(
                                                Path(__file__).resolve().parents[2]
                                                / "platform/verify_boot.py"
                                            ),
                                        ],
                                        stdout=log,
                                        stderr=subprocess.STDOUT,
                                    )
                            mapped = True
                time.sleep(2)
            time.sleep(4)


if __name__ == "__main__":
    main()
