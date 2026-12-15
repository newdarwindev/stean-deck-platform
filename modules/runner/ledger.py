"""Persistent job, reservation and event records on the right guest."""

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

ROOT = Path("/var/lib/stean/runner")
DATABASE = Path("/var/lib/stean-runner-ledger/runner.sqlite3")
LIGHT_SLOT = ROOT / "light-slot"
REPOSITORY = "stean/checks"
JOBS = {
    "checksum": "Verify the job disk checksum",
    "checksum-failure": "Check a mismatched disk checksum",
    "hold": "Wait for cancellation after checking the job disk",
}
ADDRESS = ("127.0.0.1", 17382)
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, kind TEXT NOT NULL,
  name TEXT NOT NULL, status TEXT NOT NULL, conclusion TEXT, runner_id INTEGER,
  runner_name TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS resources (
  id TEXT PRIMARY KEY, slot INTEGER NOT NULL, repository TEXT NOT NULL,
  phase TEXT NOT NULL, updated INTEGER NOT NULL, requested_job INTEGER NOT NULL,
  runner_name TEXT NOT NULL, details TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS resources_live_slot
  ON resources(slot) WHERE phase <> 'destroyed';
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, resource TEXT NOT NULL, kind TEXT NOT NULL, details TEXT NOT NULL
);
"""


def slots():
    import stat

    try:
        info = LIGHT_SLOT.lstat()
    except FileNotFoundError:
        return range(2)
    valid = stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
    return range(3 if valid else 2)


@contextmanager
def connect(write=False):
    mode = "rw" if write else "ro"
    db = sqlite3.connect(f"{DATABASE.as_uri()}?mode={mode}", uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    try:
        with db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def initialize():
    with sqlite3.connect(DATABASE) as db:
        db.executescript(SCHEMA)


def one(db, query, args=()):
    row = db.execute(query, args).fetchone()
    return dict(row) if row else None


def event(db, resource, kind, **details):
    db.execute(
        "INSERT INTO events(resource,kind,details) VALUES (?,?,?)",
        (resource, kind, json.dumps(details)),
    )


def runner(slot):
    return {"id": 100 + slot, "name": f"stean-slot-{slot}"}


def submit(kind, slot=None):
    rid = uuid4().hex
    with connect(write=True) as db:
        occupied = {
            row[0]
            for row in db.execute(
                "SELECT slot FROM resources WHERE phase <> 'destroyed'"
            )
        }
        allowed = slots()
        if slot is None:
            slot = next((number for number in allowed if number not in occupied), None)
        if slot not in allowed or slot in occupied:
            raise ValueError("Requested runner slot is disabled or busy")
        title = JOBS[kind]
        job = db.execute(
            "INSERT INTO jobs(kind,name,status) VALUES (?,?,'queued')", (kind, title)
        ).lastrowid
        run = 10000 + job
        db.execute("UPDATE jobs SET run_id=? WHERE id=?", (run, job))
        account = runner(slot)
        overlay = ROOT / "jobs" / rid / "job.qcow2"
        details = {"run_id": run, "runner_id": account["id"], "overlay": str(overlay)}
        db.execute(
            "INSERT INTO resources VALUES (?,?,?,?,?,?,?,?)",
            (
                rid,
                slot,
                REPOSITORY,
                "reserved",
                time.time_ns(),
                job,
                account["name"],
                json.dumps(details),
            ),
        )
        event(db, rid, "reserved", job=job, run_id=run, title=title)
    return {"resource_id": rid, "job_id": job, "run_id": run, "slot": slot}


def transition(row, phase, **extra):
    details = {**json.loads(row["details"]), **extra}
    with connect(write=True) as db:
        db.execute(
            "UPDATE resources SET phase=?,updated=?,details=? WHERE id=?",
            (phase, time.time_ns(), json.dumps(details), row["id"]),
        )
        if phase == "assigned":
            db.execute(
                "UPDATE jobs SET status='in_progress',runner_id=?,runner_name=? WHERE id=?",
                (details["runner_id"], row["runner_name"], row["requested_job"]),
            )
        else:
            db.execute(
                """UPDATE jobs SET status='completed',conclusion=?,runner_id=?,runner_name=?
                          WHERE id=?""",
                (
                    details["conclusion"],
                    details["runner_id"],
                    row["runner_name"],
                    row["requested_job"],
                ),
            )
        event(db, row["id"], phase, **extra)


def get_resource(db, slot):
    row = one(
        db,
        """SELECT * FROM resources WHERE slot=?
             ORDER BY (phase <> 'destroyed') DESC, updated DESC LIMIT 1""",
        (slot,),
    )
    if row:
        row["details"] = json.loads(row["details"])
    return row
