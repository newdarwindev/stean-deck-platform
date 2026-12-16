"""Read the local fixture API, guest systemd observer and reservation ledger."""

import json
from pathlib import Path
import sqlite3
import subprocess
from contextlib import closing
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor
import time
import stat

LEDGER = Path("/var/lib/stean-dashboard/ledger.sqlite")
BASE = "http://127.0.0.1:17741"
FIXTURE = Path(__file__).with_name("fixtures") / "fleet.json"


def observer(slot):
    lines = subprocess.check_output(
        [
            "systemctl",
            "show",
            f"sdp-slot@{slot}.service",
            "-p",
            "ActiveState",
            "-p",
            "InvocationID",
        ],
        text=True,
        timeout=2,
    )
    values = dict(line.split("=", 1) for line in lines.splitlines())
    return values["ActiveState"], values.get("InvocationID")


def get(path):
    with urlopen(BASE + path, timeout=2) as response:
        return json.load(response)


def association(state, resource_id, row, event, job, runner):
    if row is None:
        return "idle" if state == "inactive" else "unverified association"
    live = state in {"active", "activating", "reloading", "deactivating"}
    if live and (row["id"] != resource_id or row["phase"] == "destroyed"):
        return "unverified association"
    if job is None or not event:
        return "unverified association"
    keys = ("id", "run_id", "run_attempt", "repository")
    if (
        any(event.get(k) is None or event[k] != job.get(k) for k in keys)
        or (row["requested_job"], row["repository"]) != (job["id"], job["repository"])
        or json.loads(row["details"])["run"] != [job["run_id"], job["run_attempt"]]
    ):
        return "unverified association"
    if job.get("runner_name") or job.get("runner_id"):
        if not runner or (row["runner_name"], runner["name"], runner["id"]) != (
            job["runner_name"],
            job["runner_name"],
            job["runner_id"],
        ):
            return "unverified association"
    if row["phase"] == "destroyed":
        if state != "inactive" or job["status"] != "completed" or not job["conclusion"]:
            return "unverified association"
        return (
            job["repository"]
            + " · completed · "
            + event["name"]
            + " · "
            + job["conclusion"]
        )
    return f"{job['repository']} · {'assigned' if live and job['runner_id'] else 'reserved'} · {event['name']}"


def slot_line(slot, data):
    try:
        state, rid = observer(slot)
    except (OSError, KeyError, subprocess.SubprocessError):
        return f"Slot {slot} · observer unavailable"
    try:
        with closing(
            sqlite3.connect(LEDGER.as_uri() + "?mode=ro", uri=True, timeout=1)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            row = db.execute(
                """SELECT * FROM resources WHERE slot=? AND
                (phase!='destroyed' OR json_extract(details,'$.conclusion') IS NOT NULL)
                ORDER BY phase='destroyed', updated DESC LIMIT 1""",
                (slot,),
            ).fetchone()
            event = (
                db.execute(
                    "SELECT details FROM events WHERE resource=? AND kind='reserved' ORDER BY id LIMIT 1",
                    (row["id"],),
                ).fetchone()
                if row
                else None
            )
            job = next(
                (j for j in data["jobs"] if row and j["id"] == row["requested_job"]),
                None,
            )
            runner = next(
                (r for r in data["runners"] if job and r["id"] == job["runner_id"]),
                None,
            )
            label = association(
                state, rid, row, json.loads(event[0]) if event else {}, job, runner
            )
    except (sqlite3.Error, OSError, ValueError, KeyError):
        label = "ledger unavailable"
    return f"Slot {slot} · {state} · {label}"


def configured_profile(capacity, directory=Path("/etc/stean-fleet")):
    profiles = {
        "enable-light-slot": (3, "light"),
        "enable-third-ordinary-slot": (3, "ordinary"),
        "enable-four-mixed-slots": (4, "mixed"),
    }
    active = []
    for name, (count, profile) in profiles.items():
        try:
            flag = (directory / name).lstat()
        except FileNotFoundError:
            continue
        if flag.st_uid != 0 or flag.st_mode & 0o022 or not stat.S_ISREG(flag.st_mode):
            raise ValueError("Unsafe slot profile")
        active.append((max(capacity, count), profile))
    if len(active) > 1:
        raise ValueError("Conflicting slot profiles")
    return active[0] if active else (capacity, "standard")


def slots(data):
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(
            pool.map(
                lambda n: slot_line(n, data),
                range(configured_profile(data["capacity"])[0]),
            )
        )


def repository_text(data):
    now = time.time()
    repos = sorted(data["repositories"], key=lambda r: r["pushed"], reverse=True)[:30]
    checked = [r for r in repos if r["checked"]]
    result = [
        "LOCAL FIXTURE   ·   Repositories by last push",
        f"{len(checked)}/{len(repos)} checked   ·   {sum(r['prs'] for r in checked)} open PRs   ·   {sum(r['issues'] for r in checked)} issues",
        "",
        "Repository              Push (UTC)         PRs Issues  Branch / tip",
    ]
    for r in repos:
        name = r["name"]
        result.append(
            f"{name:22.22}  {r['pushed'][:16]}   "
            + (
                f"{r['prs']:3} {r['issues']:5}   {r['branch']} {r['sha'][:8]}  {r['committed']}  {r['subject']}"
                if r["checked"]
                else "unavailable"
            )
        )
        for job in data["jobs"]:
            if job["repository"] != name or job["status"] == "completed":
                continue
            age = max(0, int(now - job["observed"]))
            duration = int(now - job["started"])
            result.extend(
                [
                    f"    {job['name']} · run {job['run_id']}/{job['run_attempt']} · {job['status']} · {job['runner_name'] or 'unassigned'}",
                    f"      {job['step']} · {duration}s / {job['timeout']}s"
                    + (" · near timeout" if duration >= job["timeout"] * 0.9 else "")
                    + f" · {'stale' if age > 45 else 'checked'} {age}s ago",
                ]
            )
    capacity, profile = configured_profile(data["capacity"])
    result += [
        "",
        f"Runner capacity · {capacity} {profile} slots · local fixture",
        *slots(data),
        "",
    ]
    result.extend(f"  {r['name']}   {r['status']}" for r in data["runners"])
    return "\n".join(result)
