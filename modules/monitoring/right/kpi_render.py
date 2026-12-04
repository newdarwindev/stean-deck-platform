"""Build Cairo drawing instructions from the compact KPI snapshot."""
import math

from kpi_data import PROJECTS, PURPOSES

INK = "f4f7fb"
MUTED = "afc2d5"
BLUE = "69d9ee"
GREEN = "81e1ac"
GOLD = "ffca82"
RED = "ff829b"
TRACK = "3b4d63"
COLORS = ("aeb8ff", BLUE, GREEN, GOLD, "d9b6ff", "73859b")
OUTCOMES = {"passed": GREEN, "failed": RED, "errored": "ffab9f", "skipped": GOLD,
            "expected_failure": "abafff", "unexpected_success": BLUE}


class Panel:
    def __init__(self):
        self.commands = []

    def add(self, *items):
        self.commands.append("\t".join(str(item).replace("\t", " ").replace("\n", " ") for item in items))

    def text(self, x, y, caption, size=16, color=MUTED, bold=False):
        self.add("text", color, x, y, size, int(bold), caption)

    def rect(self, x, y, w, h, color):
        self.add("rect", color, x, y, w, h)

    def bar(self, x, y, width, values, total=None):
        self.rect(x, y, width, 5, TRACK)
        total = total or sum(v for v, _ in values)
        if not total:
            return
        for value, color in values:
            length = value * width / total
            if length > 0:
                self.rect(x, y, length, 5, color)
            x += length

    def graph(self, x, y, width, values, color=BLUE, bound=None, connected=True):
        finite = [v for v in values if isinstance(v, (float, int)) and math.isfinite(v)]
        self.rect(x, y + 20, width, 1, TRACK)
        if not finite:
            return
        low, high = bound or (min(0, min(finite)), max(finite))
        span = high - low or 1
        last = None
        for i, v in enumerate(values):
            if v is None:
                last = None
                continue
            px = x + 2 + i * (width - 4) / max(len(values) - 1, 1)
            py = y + 19 - min(1, max(0, (v - low) / span)) * 18
            if last and connected:
                self.add("line", color, *last, px, py)
            self.add("dot", color, px, py, 2.2)
            last = (px, py)


def amount(value):
    return "—" if value is None else f"{value:,.0f}"


def secs(value):
    return "—" if value is None else f"{value:g} s"


def changes(p, y, project):
    x = 238
    pr = project.get("pr", {})
    history = sorted(project.get("changes", []), key=lambda row: row["observed_at"])
    current = next((c for c in reversed(history) if c["pr_head"] == pr.get("head") and c["pr"] == pr["number"]), None)
    if not current:
        p.text(x, y+25, "Awaiting line counts", 20, MUTED, True)
        return
    totals = current["totals"]
    sums = {key: sum(t[key] for t in totals.values()) for key in ("added", "removed", "files", "unavailable")}
    p.text(x, y+27, f"+{sums['added']:,}  /  −{sums['removed']:,}", 26, INK, True)
    p.text(x, y+51, f"{sums['files']} files  ·  {sums['added']-sums['removed']:+,} net  ·  {sums['unavailable']} uncountable")
    p.bar(x, y+61, 295, [(totals[k]["added"] + totals[k]["removed"], c) for k,c in zip(PURPOSES,COLORS)])
    for i, (label, color) in enumerate(zip(("Prod", "Tool", "Test", "Docs", "Review", "Excl"), COLORS)):
        p.text(x + i*50, y+82, label, 12, color)
    net = [sum(t["added"]-t["removed"] for t in row["totals"].values()) for row in history[-18:]]
    p.graph(x, y+84, 295, net)


def timing(p, y, row, peer, pr, months):
    x = 570
    if not row or (pr.get("ci") and pr["ci"] != "completed"):
        status = (pr.get("ci") or "awaiting receipt").replace("_", " ").capitalize()
        p.text(x, y+27, status, 22, GOLD, True)
        if pr.get("attempt"):
            p.text(x, y+51, f"Attempt {pr['attempt']}  ·  {pr['active_jobs']} active jobs")
        return
    p.text(x, y+27, secs(row["elapsed_seconds"]), 26, INK, True)
    p.text(x+91, y+25, f"{row['status']}  ·  attempt {row['attempt']}", 14)
    jobs = row["jobs"]
    waits = [j["wait_seconds"] for j in jobs if j["wait_seconds"] is not None]
    runners = [j["runner_seconds"] for j in jobs if j["runner_seconds"] is not None]
    p.text(x, y+49, f"Span {secs(row['job_span_seconds'])}  ·  Queue {secs(max(waits, default=None))}  ·  Runner {secs(max(runners, default=None))}", 14)
    maximum = max([r[k] or 0 for r in peer for k in ("elapsed_seconds", "job_span_seconds")], default=1)
    p.graph(x, y+52, 144, [r["elapsed_seconds"] for r in peer], BLUE, (0, maximum))
    p.graph(x, y+52, 144, [r["job_span_seconds"] for r in peer], GREEN, (0, maximum))
    phases = [(step["seconds"], step["phase"]) for job in jobs for step in job["steps"]
              if step["seconds"] is not None]
    if phases:
        def phase_color(phase):
            return {"hosted_setup": COLORS[0], "checkout": BLUE, "dependency_setup": GOLD,
                    "tests": GREEN}.get(phase, COLORS[4])
        p.bar(x+152, y+59, 136, [(seconds, phase_color(phase)) for seconds, phase in phases])
        p.text(x+152, y+76, "Setup / deps / tests", 12)
    cohort = row["cohort"]
    month_cohort = [cohort[0], cohort[1], cohort[2], cohort[4], cohort[3]]
    groups = [(month, g) for month, m in sorted(months.items()) for g in m["groups"]
              if g["metric"] == "elapsed_seconds" and g["outcome"] == row["status"]
              and g["cohort"] == month_cohort and g["n"]]
    if groups:
        month, g = groups[-1]
        caption = f"{month} · p50 {g['p50']:g} / p90 {g['p90']:g} / p95 {g['p95']:g}s · n={g['n']}, missing={g['missing']}"
    else:
        caption = f"{len(peer)} comparable attempts  ·  {row['cohort'][3]} cache"
    p.text(x, y+87, caption, 13)
    p.text(x, y+100, f"Submit → jobs {secs(row['submission_to_last_job_seconds'])} / terminal {secs(row['submission_to_terminal_seconds'])}", 12)


def tests(p, y, row, peer):
    x = 895
    current = row and row["tests"]
    if not current:
        p.text(x, y+25, "Awaiting native receipt", 20, MUTED, True)
        return
    outcome = current["outcomes"]
    p.text(x, y+27, f"{amount(outcome.get('passed', 0))} passed" if outcome else f"{amount(current['native'])} native ran", 25, GREEN, True)
    items = [(outcome.get(k, 0), color) for k, color in OUTCOMES.items()]
    p.text(x, y+49, " / ".join(f"{outcome.get(k, 0)} {label}" for k,label in
           (("failed","fail"),("errored","error"),("skipped","skip"),("expected_failure","xfail"),("unexpected_success","xpass"))), 12)
    p.bar(x, y+57, 292, items)
    p.text(x, y+80, f"{current['discovered']} found · {current['started']} started · {current['changed']} changed · {current['reused']} reused", 12)
    for key, color in OUTCOMES.items():
        stats = [r["tests"]["outcomes"].get(key, 0) if r["tests"] and r["tests"]["outcomes"] else None for r in peer]
        if any(stats):
            p.graph(x, y+82, 292, stats, color,
                    (0, max((sum(r["tests"]["outcomes"].values()) for r in peer if r["tests"]), default=1)))
    if current["native"]:
        p.text(x+159, y+28, f"{current['native']} native / {current['skipped']} skipped", 13)


def coverage(p, y, row, peer):
    x = 1232
    current = row and row["coverage"]
    if not current or not current["eligible"]:
        p.text(x, y+27, "—", 25, MUTED, True)
        p.text(x, y+51, "No coverage receipt")
        return
    n, d = current["covered"], current["eligible"]
    p.text(x, y+27, f"{n/d:.1%}", 28, INK, True)
    p.text(x, y+51, f"{n:,} / {d:,} eligible lines")
    p.bar(x, y+61, 240, [(n, BLUE)], d)
    values = [c["covered"]/d if (c := r["coverage"]) and
              c["scope"] == current["scope"] and c["eligible"] == d else None for r in peer]
    p.graph(x, y+78, 240, values, BLUE, (0, 1))
    p.text(x, y+100, f"{current['scope'][0]} {current['scope'][1]}  ·  0–100%", 12)


def latency(p, y, name, project):
    x = 1510
    deposit = name == "runspindle"
    limit = 120 if deposit else 60
    p.text(x, y+25, "Deposit recovery" if deposit else "A → B teach-back", 22, INK, True)
    rows = project.get("latency", [])
    for i, (scope, color) in enumerate((("synthetic", BLUE), ("live", GREEN))):
        series = [r for r in rows if r["scope"] == scope]
        label = ("Fixture verified · time unpublished" if i == 0 else
                 ("Integrated product · awaiting evidence" if deposit else f"Staffed call · #94 {project.get('pr', {}).get('staffed_issue', 'open')}"))
        if series:
            last = series[-1]
            label = f"{scope.capitalize()}  {secs(last['seconds']) if last['seconds'] is not None else last['verdict']}  ·  n={sum(r['seconds'] is not None for r in series)}"
            p.graph(x+232, y+31+i*25, 155, [r["seconds"] for r in series], color, (0, limit), False)
        p.text(x, y+51+i*25, label, 15, color)
    p.text(x, y+98, f"Fixture deadline {limit}s", 12)


def render(model):
    p = Panel()
    p.rect(0, 0, 1920, 38, "192636")
    p.text(18, 27, "Engineering KPIs", 23, INK, True)
    p.text(229, 25, "Isolated Deck", 16)
    p.text(1510, 25, "Local synthetic workflow receipts", 15)
    for x, label in ((18,"PROJECT"),(238,"PR CHANGES"),(570,"CI TIMING"),(895,"NATIVE TESTS"),
                     (1232,"LINE COVERAGE"),(1510,"WITNESSED LATENCY")):
        p.text(x, 56, label, 14, MUTED, True)
        if x != 18:
            p.rect(x-14, 46, 1, 216, TRACK)
    p.rect(18, 167, 1882, 1, TRACK)
    for y, name in zip((58, 168), PROJECTS):
        project = model.get(name, {})
        pr = project.get("pr", {})
        p.text(18, y+30, "Runspindle" if name == "runspindle" else "Camera Lab", 24, INK, True)
        if pr:
            p.text(18, y+55, f"#{pr['number']}  ·  {pr['head'][:7]}  ·  {pr['state']}", 15)
        checked = project.get("checked")
        p.add("age", GOLD if project.get("offline") else MUTED, 18, y+79, 14, checked or 0,
              "Offline" if project.get("offline") else "Checked")
        attempts = [r for r in project.get("attempts", []) if r["cohort"][2] == "push"]
        current = [r for r in attempts if r["checked_out_sha"] == pr.get("head")]
        row = max(current, key=lambda r: (int(r["run_id"]), int(r["attempt"])), default=None)
        peer = [r for r in attempts if row and
                (r["cohort"], r["status"], int(r["attempt"]) == 1) ==
                (row["cohort"], row["status"], int(row["attempt"]) == 1)][-24:]
        changes(p, y, project)
        timing(p, y, row, peer, pr, project.get("months", {}))
        tests(p, y, row, peer)
        coverage(p, y, row, peer)
        latency(p, y, name, project)
    return p.commands
