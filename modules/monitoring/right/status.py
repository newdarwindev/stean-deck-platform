"""Format local host state for the right-hand Conky widget."""

import shutil
import subprocess


def lines(*args):
    try:
        return subprocess.check_output(
            args, text=True, timeout=3, stderr=subprocess.DEVNULL
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        return None


for slot in [0, 1, 2]:
    state = lines(
        "systemctl", "show", "-p", "ActiveState", "--value", f"sdp-slot@{slot}.service"
    )
    print(f"Slot {slot}   {(state or ['unavailable'])[0]}")
for label, cmd in [
    ("Docker", ["docker", "ps", "--format", "{{.Names}}"]),
    (
        "Running pods",
        [
            "kubectl",
            "get",
            "pods",
            "-A",
            "--field-selector=status.phase=Running",
            "-o",
            "name",
        ],
    ),
]:
    rows = lines(*cmd)
    print(
        label,
        "unavailable"
        if rows is None
        else str(len(rows)) + "  " + ", ".join(rows[:3]).replace("$", ""),
    )
used, total = shutil.disk_usage("/")[1::-1]
print(f"Root    {100 * used / total:.0f}% used")
