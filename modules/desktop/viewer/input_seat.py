"""Require real, enabled QEMU input devices on the dedicated Xorg seat."""

from pathlib import Path
import re
import socket
import subprocess
import sys
import time


def output(*args):
    return subprocess.check_output(args, text=True, timeout=8).strip()


def devices(listing, props):
    present = set()
    for row in listing.splitlines():
        # XTEST slaves accept synthetic clicks even with no Xorg input driver.
        found = re.search(r"id=(\d+)\s+\[slave\s+(pointer|keyboard)\b", row)
        if not found or "XTEST" in row or "Power Button" in row:
            continue
        properties = props(found[1])
        if re.search(
            r'Device Node \(\d+\):\s+"/dev/input/event\d+"', properties
        ) and re.search(r"Device Enabled \(\d+\):\s+1\b", properties):
            present.add(found[2])
    return present


def connected():
    return devices(
        output("xinput", "list", "--short"),
        lambda n: output("xinput", "list-props", n),
    )


def managed_seat():
    seat = output("loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value")
    if not seat:
        return False
    properties = output(
        "loginctl",
        "show-session",
        seat,
        "-p",
        "Name",
        "-p",
        "Type",
        "-p",
        "Service",
        "-p",
        "LockedHint",
        "-p",
        "Active",
    )
    return {
        "Name=deck",
        "Type=x11",
        "Service=lightdm-autologin",
        "LockedHint=no",
        "Active=yes",
    } <= set(properties.splitlines())


def activate():
    # Xorg loads InputClass rules at startup. Only refresh a known driverless
    # autologin seat, including a retried migration. Disabled devices count
    # as present here. Do not override an operator setting.
    if not (
        socket.gethostname().split(".")[0] == "viewer"
        and Path("/opt/stean/.persistent-workstation").exists()
        and managed_seat()
        and not any(
            "XTEST" not in row and "[slave" in row and "Power Button" not in row
            for row in output("xinput", "list", "--short").splitlines()
        )
    ):
        return
    print("Activating the viewer keyboard and pointer in LightDM", flush=True)
    subprocess.run(
        ["sudo", "systemctl", "try-restart", "lightdm.service"], check=True, timeout=45
    )
    for _ in range(60):
        time.sleep(1)
        try:
            if (
                managed_seat()
                and connected() == {"keyboard", "pointer"}
                and "Xfwm" in output("wmctrl", "-m")
            ):
                return
        except (OSError, subprocess.SubprocessError):
            continue
    raise RuntimeError("Viewer did not attach the new input devices")


if __name__ == "__main__":
    if sys.argv[1:] == ["--activate"]:
        activate()
    elif connected() != {"keyboard", "pointer"}:
        sys.exit(
            "Viewer input is incomplete. Check Xorg libinput and the QEMU devices."
        )
    else:
        print("Viewer keyboard and pointer enabled")
