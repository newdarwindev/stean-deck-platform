"""Run the deployment stages with one installation configuration."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/hypervisor"))
from installation import check_storage
check_storage()
if shutil.disk_usage("/").free < 30 * 1024**3:
    raise RuntimeError("Root requires at least 30 GiB free before deployment")
from installation import settings
if settings.get("mount") == "/srv/stean-deck":
    report = json.loads(subprocess.check_output([
        "sudo", "-n", "lvs", "pve/data", "--reportformat", "json",
        "--units", "b", "--nosuffix", "-o", "lv_size,data_percent"
    ], text=True))
    pool = report["report"][0]["lv"][0]
    free = float(pool["lv_size"]) * (1 - float(pool["data_percent"]) / 100)
    if free < 100 * 1024**3:
        raise RuntimeError("Thin pool requires 100 GiB physical headroom before staging")
state = Path(os.environ.get("SDP_STATE", Path.home() / ".local/state/stean-deck-platform"))
subprocess.run(["make", "render", "STATE=" + str(state)], cwd=ROOT, check=True)
subprocess.run(["make", "deploy", "STATE=" + str(state)], cwd=ROOT, check=True)
