"""Build chart cohorts from the packaged attempt receipts."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import math
import re

PROJECTS = {"runspindle": (166, "validation.yml"), "meeting-camera-lab": (100, "ci.yml")}
SHA = re.compile(r"[a-f0-9]{40}")
PURPOSES = ("product", "tooling", "tests", "docs", "review", "excluded")


def churn(entry):
    totals = entry.get("totals")
    if not totals or not SHA.fullmatch(entry.get("merge_base") or ""):
        return None
    return {k: entry[k] for k in ("merge_base", "pr_head")} | {
        "totals": {name: {k: int(totals[name][k]) for k in ("added", "removed", "files", "unavailable")}
                   for name in PURPOSES}}


def compact_attempts(receipts):
    """Reconcile outcomes within a run without saving individual case IDs."""
    cases = {}
    first = {}
    summaries = {}
    rows = []
    for row in sorted(receipts, key=lambda item: int(item["attempt"])):
        attempt = int(row["attempt"])
        for item in row["observations"]:
            scope = (item["suite"], item["shard"], item.get("target"))
            if "native_ran" in item:
                summaries[scope] = (item["native_ran"], item["skipped"])
            elif item.get("case_id"):
                key = (*scope, item["case_id"])
                ownership, initial = cases.get(key, (attempt, {}))
                observed = dict(initial)
                for field in ("discovered", "started", "outcome"):
                    if item.get(field):
                        observed[field] = item[field]
                cases[key] = (attempt if item.get("started") or item.get("outcome") else ownership, observed)
                if item.get("outcome"):
                    first.setdefault(key, item["outcome"])
        outcomes = Counter(item["outcome"] for _, item in cases.values() if item.get("outcome"))
        tests = dict(outcomes=outcomes, started=sum(bool(i.get("started")) for _, i in cases.values()),
                     discovered=sum(bool(i.get("discovered")) for _, i in cases.values()),
                     reused=sum(a != attempt for a, _ in cases.values()),
                     changed=sum(i.get("outcome") != first[k] for k, (_, i) in cases.items() if k in first),
                     native=sum(x[0] for x in summaries.values()), skipped=sum(x[1] for x in summaries.values()))
        coverage = row.get("coverage")
        if coverage:
            eligible, covered = [sum(len(set(f[key])) for f in coverage["files"].values())
                                 for key in ("eligible", "covered")]
            coverage = dict(scope=[coverage[k] for k in ("tool", "version", "scope_digest")],
                            eligible=eligible, covered=covered)
        jobs = row["jobs"]
        cohort = [row["workflow_path"], row.get("workflow_blob"), row["event"], row["cache"],
                  sorted([j["job_key"], j["runner_class"]] for j in jobs)]
        rows.append({k: row.get(k) for k in (
            "run_id", "attempt", "checked_out_sha", "status", "elapsed_seconds",
            "job_span_seconds", "submission_to_terminal_seconds", "submission_to_last_job_seconds",
            "started_at", "evidence_url")} | dict(cohort=cohort, tests=tests if cases or summaries else None,
                coverage=coverage, jobs=[{k: j.get(k) for k in
                    ("job_key", "runner_class", "wait_seconds", "runner_seconds", "steps")} for j in jobs],
                changes=[(p["pr"], result) for p in row.get("pull_requests", []) if (result := churn(p))]))
    return rows


def percentile(values,q):
    if not values:
        return None
    values=sorted(values)
    rank=(len(values)-1)*q
    l=math.floor(rank)
    return values[l]+(rank-l)*(values[math.ceil(rank)]-values[l])


def model(directory=Path(__file__).with_name("fixtures")):
    result={}
    for name,(number,_) in PROJECTS.items():
        runs=defaultdict(list)
        latency=[]
        for path in sorted(directory.glob(name+"-*.json")):
            row=json.loads(path.read_text())
            if (row["repository"]!=name or row["evidence_url"]!=path.name or
                path.stem!=f"{name}-{row['run_id']}-{row['attempt']}"):
                raise ValueError("KPI receipt identity mismatch")
            runs[row["run_id"]].append(row)
            latency.append(row["latency"])
        attempts=sorted((a for run in runs.values() for a in compact_attempts(run)),key=lambda a:a["started_at"])
        if not attempts:
            result[name]={}
            continue
        latest=attempts[-1]
        groups=defaultdict(list)
        for a in attempts:
            wf,blob,event,cache,runners=a["cohort"]
            key=(a["started_at"][:7],json.dumps([wf,blob,event,runners,cache]),a["status"],a["attempt"]==1)
            groups[key].append(a["elapsed_seconds"])
        months=defaultdict(lambda: {"groups":[]})
        for (month,cohort,status,first),values in groups.items():
            if first!=(latest["attempt"]==1):
                continue
            present=[v for v in values if v is not None]
            months[month]["groups"].append(dict(metric="elapsed_seconds",cohort=json.loads(cohort),outcome=status,
                n=len(present),missing=len(values)-len(present),**{f"p{q}":percentile(present,q/100) for q in (50,90,95)}))
        result[name]=dict(pr=dict(number=number,head=latest["checked_out_sha"],state="fixture"),attempts=attempts,
            changes=[dict(c,pr=pr,observed_at=a["started_at"]) for a in attempts for pr,c in a["changes"]],
            latency=latency,months=months)
    return result
