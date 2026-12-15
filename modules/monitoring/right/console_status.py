"""Format local host state for the right-hand Conky widget."""

from concurrent.futures import ThreadPoolExecutor
import shutil
import subprocess


def lines(*args):
    try:
        return subprocess.check_output(
            args, text=True, timeout=3, stderr=subprocess.DEVNULL
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        return None


checks = [
    ("Slots", ["python3", "/opt/stean/modules/runner/view.py"]),
    ("Docker", ["docker", "ps", "--format", "{{.Names}}"]),
    (
        "Running pods",
        [
            "kubectl",
            "--request-timeout=2s",
            "get",
            "pods",
            "-A",
            "--field-selector=status.phase=Running",
            "-o",
            "name",
        ],
    ),
]
with ThreadPoolExecutor(max_workers=len(checks)) as workers:
    results = workers.map(lambda item: lines(*item[1]), checks)
    for (label, _), rows in zip(checks, results, strict=True):
        if label == "Slots" and rows:
            print("\n".join(rows))
        else:
            value = "unavailable" if rows is None else str(len(rows))
            sample = ", ".join((rows or [])[:3]).replace("$", "")
            print(f"{label}  {value}  {sample}"[:74])

processes = lines("ps", "-eo", "pid=,s=,rss=,comm=")
for row in processes or []:
    pid, state, rss, name = row.split(maxsplit=3)
    if name.startswith("qemu-system") or name in (
        "dockerd",
        "containerd",
        "k3s-server",
    ):
        print(f"{name}  {pid}  {state}  {int(rss) // 1024} MiB")
used, total = shutil.disk_usage("/")[1::-1]
print(f"Root    {100 * used / total:.0f}% used")
