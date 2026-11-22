"""Read the slot socket, SQLite reservations and repository inventory as operator."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
from urllib.request import urlopen

from attribution import attribute
import ledger

BASE = "http://%s:%s" % ledger.ADDRESS


def get(path):
    with urlopen(BASE + path, timeout=2) as response:
        return json.load(response)


def slot_status(slot):
    result = {"slot": slot}
    try:
        with ledger.connect() as db:
            resource = ledger.get_resource(db, slot)
            if resource:
                reservation = ledger.one(
                    db,
                    """SELECT details FROM events
                    WHERE resource=? AND kind='reserved' ORDER BY id LIMIT 1""",
                    (resource["id"],),
                )
                title = (
                    json.loads(reservation["details"])["title"] if reservation else None
                )
                job = get(f"/jobs/{resource['requested_job']}")
                if job["runner_id"] is not None:
                    account = get(f"/runners/{job['runner_id']}")
                    if account != {"id": job["runner_id"], "name": job["runner_name"]}:
                        job = None
            else:
                job, title = None, None
            return {**result, **attribute(get(f"/slots/{slot}"), resource, job, title)}
    except sqlite3.Error:
        return {**result, "state": "unavailable ledger"}
    except (OSError, ValueError, KeyError):
        return {**result, "state": "unverified association"}


def status():
    try:
        slots = get("/slots")
    except OSError:
        slots = ledger.slots()
    with ThreadPoolExecutor(max_workers=3) as workers:
        return list(workers.map(slot_status, slots))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--repositories", action="store_true")
    args = parser.parse_args()
    if args.repositories:
        try:
            rows = get("/repositories")
        except OSError:
            print("Repository inventory unavailable")
            return
        for row in rows:
            print(f"{row['name']}  {row['open_prs']} PRs  {row['open_issues']} issues")
            print(row["tip"][:85])
        print(f"{len(rows)}/{len(rows)} repositories checked")
    elif args.json:
        print(json.dumps(status()))
    else:
        for row in status():
            details = " · ".join(
                str(row[key]) for key in ("state", "conclusion", "job") if key in row
            )
            print(f"Slot {row['slot']}  {details}")


if __name__ == "__main__":
    main()
