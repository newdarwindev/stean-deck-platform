"""Run a retained claim operation with independent host capacity accounting."""

import argparse
from datetime import date
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/hypervisor"))
from guest import PROFILE, STATE, ssh

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "action", choices=("prepare", "copy", "cutover", "rollback", "resume")
    )
    ap.add_argument("deployment")
    ap.add_argument("--target")
    ap.add_argument("--size")
    ap.add_argument("--owner")
    ap.add_argument("--purpose")
    ap.add_argument("--review", type=date.fromisoformat)
    ap.add_argument("--growth-mib", type=int)
    ap.add_argument("--planned-import-mib", type=int, default=0)
    args = ap.parse_args()
    cmd = [
        "sudo",
        "python3",
        "/opt/stean/modules/workloads/claim_move.py",
        args.action,
        args.deployment,
    ]
    payload = None
    if args.action == "prepare":
        if (
            not all(
                [
                    args.target,
                    args.size,
                    args.owner,
                    args.purpose,
                    args.review,
                    args.growth_mib,
                ]
            )
            or args.growth_mib <= 0
            or args.planned_import_mib < 0
        ):
            ap.error(
                "Specify allocation, purpose, owner, physical growth and review date"
            )
        host = json.loads(
            subprocess.check_output(
                [
                    "sudo",
                    "-n",
                    "lvs",
                    "--units",
                    "b",
                    "--nosuffix",
                    "--reportformat",
                    "json",
                    "-o",
                    "lv_name,lv_size,data_percent,metadata_percent,pool_lv",
                    "pve",
                ]
            )
        )
        vols = host["report"][0]["lv"]
        pool = next(v for v in vols if v["lv_name"] == "data")
        headroom = float(pool["lv_size"]) * (1 - float(pool["data_percent"]) / 100)
        growth = args.growth_mib * 1024**2
        if (
            shutil.disk_usage("/").free < 30 * 1024**3
            or headroom - growth < 100 * 1024**3
            or shutil.disk_usage(STATE).free < growth
        ):
            raise ValueError("Insufficient root reserve or shared thin-pool headroom")
        record = dict(
            owner=args.owner,
            purpose=args.purpose,
            review=args.review.isoformat(),
            estimatedGrowthBytes=growth,
            plannedImportBytes=args.planned_import_mib * 1024**2,
            thinVolumes=vols,
            rootFreeBytes=shutil.disk_usage("/").free,
            rollback="Original retained PVC of " + args.deployment,
        )
        with (STATE / "claim-allocations.jsonl").open("a") as file:
            file.write(json.dumps(record) + "\n")
        cmd += ["--target", args.target, "--size", args.size]
        payload = json.dumps(record).encode()
    ssh(PROFILE["roles"]["left"]["ssh"], shlex.join(cmd), input=payload)
