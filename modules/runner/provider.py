"""Serve only packaged lab evidence and initialize stable synthetic reservations."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"monitoring/right"))
from fleet import FIXTURE,LEDGER,observer


def seed(data):
    LEDGER.parent.mkdir(exist_ok=True)
    with sqlite3.connect(LEDGER) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS resources(id TEXT PRIMARY KEY,slot INTEGER,
                    repository TEXT,phase TEXT,updated REAL,requested_job INTEGER,runner_name TEXT,details TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,resource TEXT,kind TEXT,details TEXT,
                    UNIQUE(resource,kind))""")
        for slot,job in enumerate(data["jobs"]):
            state,rid=observer(slot)
            if slot==0 and not (state=="active" and rid):
                continue
            if slot!=0:
                rid=f"fixture-resource-{slot}"
            phase="destroyed" if job["conclusion"] else "registered"
            details=json.dumps(dict(run=[job["run_id"],job["run_attempt"]],conclusion=job["conclusion"]))
            db.execute("INSERT OR IGNORE INTO resources VALUES(?,?,?,?,?,?,?,?)",
                (rid,slot,job["repository"],phase,time.time(),job["id"],job["runner_name"],details))
            db.execute("INSERT OR IGNORE INTO events(resource,kind,details) VALUES(?,?,?)",
                (rid,"reserved",json.dumps(job)))


class FixtureAPI(BaseHTTPRequestHandler):
    def do_GET(self):
        sample=json.loads(FIXTURE.read_text())
        for j in sample["jobs"]:
            j["observed"]=time.time()-j["sample_age"]
            j["started"]=time.time()-j["elapsed"]
        routes={"/snapshot":sample,"/repositories":sample["repositories"],"/runners":sample["runners"],
                "/jobs":sample["jobs"]}
        if self.path not in routes:
            self.send_error(404)
            return
        body=json.dumps(routes[self.path]).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self,*args):
        pass


if __name__=="__main__":
    if sys.argv[1:]==["seed"]:
        seed(json.loads(FIXTURE.read_text()))
    else:
        ThreadingHTTPServer(("127.0.0.1",17741),FixtureAPI).serve_forever()
