"""Run the pinned Homelike Conky components with scoped Stean data.

Do not use the GitHub polling loop, fleet database, host configuration or paths
from the source desktop. Streams live in the operator's private runtime dir.
"""

from datetime import datetime
from functools import lru_cache
from importlib import import_module
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

BASE = Path(__file__).resolve().parent
SOURCE = BASE.parents[2] / "packaged/homelike-kpi-conky"
SIZES = {"clock": (508, 774), "repos": (1376, 774), "kpi": (1896, 270)}


@lru_cache(maxsize=1)
def package():
    if not (SOURCE / "kpi.lua").is_file():
        raise RuntimeError("Install the locked Conky package")
    # The packaged scripts use sibling imports. Avoid the legacy console's
    # similarly named modules, including on an in-place upgrade.
    sys.path.insert(0, str(SOURCE))
    try:
        result = SimpleNamespace(
            **{
                key: import_module(name)
                for key, name in [
                    ("drawing", "panel"),
                    ("desktop", "desktop_metrics"),
                    ("charts", "kpi_render"),
                    ("actions", "live_actions"),
                    ("repos", "github-repos"),
                ]
            }
        )
        if any(
            Path(mod.__file__).resolve().parent != SOURCE.resolve()
            for mod in vars(result).values()
        ):
            raise RuntimeError(
                "Desktop implementation did not come from the verified package"
            )
        return result
    finally:
        sys.path.remove(str(SOURCE))


def project_models(model):
    result = {}
    for name, project in model.items():
        if not project or not project.get("attempts"):
            result[name] = {}
            continue
        latest = project["attempts"][-1]
        pr = dict(
            project["pr"],
            run=latest["run_id"],
            attempt=latest["attempt"],
            ci="completed",
            result=latest["status"],
            measurement=latest["cohort"][2] == "pull_request",
        )
        result[name] = {**project, "pr": pr}
    return result


def kpi_stream(model):
    chart = package().charts
    sink = {}

    def publish(name, content):
        if name != "panel.tsv":
            raise ValueError("Unexpected KPI target")
        sink[name] = content

    # kpi_render writes a single panel via its publisher. Keep upstream code
    # intact and redirect only that final write to this window's private sink.
    original = chart.publish
    try:
        chart.publish = publish
        chart.render(project_models(model))
    finally:
        chart.publish = original
    rows = []
    for line in sink["panel.tsv"].splitlines():
        fields = line.split("\t")
        if fields[0] == "age":
            fields = ["text", *fields[1:5], "0:205:left:sans", "Local workflow receipt"]
        elif fields[0] == "text" and fields[-1] == "GitHub   /   Every 5 min":
            fields[-1] = "Stean   /   Local replay"
        rows.append("\t".join(fields))
    return "\n".join(rows) + "\n"


def repo_snapshot(data, now):
    repos = []
    coverage = {}
    for r in sorted(data["repositories"], key=lambda x: x["pushed"], reverse=True)[:30]:
        name = r["name"]
        coverage[name] = dict(ok=r["checked"], checked=now if r["checked"] else None)
        # Unknown counts are excluded from header sums. The row and summary
        # are explicitly marked incomplete when building the drawing stream.
        item = dict(
            name=name,
            pushedAt=r["pushed"],
            pullRequests=dict(totalCount=r["prs"] if r["checked"] else 0),
            issues=dict(totalCount=r["issues"] if r["checked"] else 0),
        )
        if r["checked"]:
            commit = datetime.fromisoformat(r["pushed"].replace("Z", "+00:00"))
            stamp = commit.strftime("%Y-") + r["committed"].replace(" ", "T").replace(
                "Z", "+00:00"
            )
            item["defaultBranchRef"] = dict(
                name=r["branch"],
                target=dict(
                    oid=r["sha"], committedDate=stamp, messageHeadline=r["subject"]
                ),
            )
        repos.append(item)
    runs = {}
    for j in data["jobs"]:
        key = f"{j['repository']}/{j['run_id']}/{j['run_attempt']}"
        run = runs.setdefault(
            key, dict(jobs=[], inactive_jobs=[], checked=j["observed"])
        )
        run["checked"] = min(j["observed"], run["checked"])
        if j["status"] == "completed":
            run["inactive_jobs"].append(j["id"])
        else:
            # A GitHub-side job name is not proof that a live VM belongs to
            # that job. Only fleet.slots may assert a guest association.
            run["jobs"].append(
                dict(
                    id=j["id"],
                    status=j["status"],
                    name=j["name"],
                    workflow_name=f"Run {j['run_id']}",
                    run_id=j["run_id"],
                    run_attempt=j["run_attempt"],
                    step={"name": j["step"]},
                    checked=j["observed"],
                    started_at=j["started"],
                )
            )
    return dict(
        owner="Local replay",
        published=now,
        discovered=now,
        discovery_ok=True,
        coverage=coverage,
        repos=repos,
        runs=runs,
        slots_ok=True,
        pr_inventory_ok=False,
        config={
            "job_timeout_seconds": min(
                (j["timeout"] for j in data["jobs"]), default=600
            )
        },
    )


def repo_stream(snapshot, now):
    source = package()
    panel = source.repos.render(snapshot, now)
    _, groups, extra, _ = source.repos.grouped(snapshot, [], now)
    rows = next(iter(source.repos.table_pages(snapshot["repos"], groups, extra)), [])
    top = 115 if any(j for _, _, j in rows) else 98
    step = min(22.2, (764 - top) / max(1, len(rows)))
    height = min(774, round(top + len(rows) * step) + 9) if rows else 440
    for n, (_rank, r, job) in enumerate(rows):
        if job or snapshot["coverage"].get(r["name"], {}).get("ok"):
            continue
        y = round(top + n * step)
        panel.rect(346, y + 1, 1014, round(step), source.drawing.ALT)
        panel.text(
            349,
            y + 16,
            "Inventory unavailable   ·   excluded from totals",
            13,
            source.drawing.GOLD,
        )
        panel.text(818, y + 16, "Commit unavailable", 13, source.drawing.GOLD)
    label = f"Local replay   /   Top {len(snapshot['repos'])} by last push"
    content = (
        panel.stream()
        .replace(label, "Local replay   /   By push")
        .replace("GITHUB CHECKS", "PR CHECKS")
        .replace("No default-branch commit", "Unknown")
    )
    return content, height


def resources_stream(role, summary, processes, guests, disks, slot_rows, now):
    source = package()
    native = source.desktop
    pods = summary.get("pods")
    label = "K3s {}/{} ready".format(*pods) if pods else "K3s unavailable"
    local = summary.get("local", {})
    reasons = [
        name
        for name, count, phase in local.get("pods", [])
        if phase != "Running" or count.split("/")[0] != count.split("/")[1]
    ]
    readings = dict(
        workloads=(guests, summary.get("docker"), label, ", ".join(reasons)),
        processes=processes,
        storage=disks,
    )
    if role == "right" and slot_rows:
        values = [["Strix slot " + row.removeprefix("Slot ")] for row in slot_rows]
        readings["runners"] = (
            "active",
            "guest",
            values,
            "Local replay   /   reservations joined to guest units",
            now,
        )
    panel = native.clock_panel(readings, now)
    colors = source.drawing
    # Only show sections with a source in this guest. The two clock faces,
    # dynamic history graphs, processes, workloads and storage are upstream.
    if role == "left":
        panel.rect(0, 104, 508, 122, colors.SURFACE)
        native.section(panel, 104, "Observability", colors.LILAC)
        for n, (key, value, tone) in enumerate(summary.get("services", [])[:5]):
            y = 145 + n * 17
            panel.text(16, y, key, 13, colors.BODY, False, 225)
            panel.text(
                492,
                y,
                value,
                13,
                colors.GREEN if tone == "live" else colors.GOLD,
                True,
                224,
                "right",
            )
    panel.rect(0, 226, 508, 129, colors.BG)
    native.section(
        panel,
        226,
        "Strix   /   Physical host" if role == "right" else "Storage & export queues",
        colors.BLUE,
    )
    tones = dict(
        live=colors.GREEN,
        warning=colors.GOLD,
        danger=colors.RED,
        accent=colors.LILAC,
        muted=colors.MUTED,
    )
    for n, (key, value, tone) in enumerate(summary.get("extra", [])[:6]):
        y = 265 + n * 16
        panel.text(16, y, key, 13, colors.BODY, False, 227)
        panel.text(492, y, value, 13, tones.get(tone, colors.BODY), True, 230, "right")
    content = panel.stream().replace(
        "Strix dispatcher active", "Stean   /   local replay"
    )
    content = content.replace("Actions runners", "Guest slots").replace(
        "HOST SHARE", "GUEST SHARE"
    )
    if role == "left":
        content = content.replace("VMs  ?", "VMs  n/a").replace(
            "Docker  ?", "Docker  n/a"
        )
    return content


def publish(directory, kind, stream):
    if kind not in SIZES:
        raise ValueError("Unexpected panel")
    path = (
        directory / ("conky-" + kind + ".tsv")
        if kind != "kpi"
        else directory / "conky-kpi/panel.tsv"
    )
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(stream)
    temp.replace(path)


def conky(directory, kind, lua=BASE / "desktop_panel.lua"):
    if kind not in SIZES:
        raise ValueError("Unexpected panel")
    env = dict(
        os.environ,
        XDG_RUNTIME_DIR=str(directory),
        XDG_STATE_HOME=str(directory),
        CONKY_DIR=str(SOURCE),
        STEAN_PANEL=kind,
        STEAN_LUA=str(lua),
        STEAN_ADAPTER=str(BASE / "desktop_panel.lua"),
        CONKY_X11_BACK_BUFFER="0",
    )
    return ["stdbuf", "-oL", "conky", "-c", str(BASE / "metrics.conf")], env


def frame(directory, kind, stream, lua=BASE / "desktop_panel.lua"):
    publish(directory, kind, stream)
    cmd, env = conky(directory, kind, lua)
    result = subprocess.run(
        [*cmd, "-i", "1"],
        text=True,
        capture_output=True,
        env=env,
        timeout=8,
        check=True,
    )
    if "FRAME " + kind not in result.stdout.splitlines():
        raise RuntimeError("Conky did not finish its image")
    return (directory / (kind + ".png")).read_bytes()


def bands(kind, width, height):
    """Keep columns and their labels together instead of shrinking the entire strip."""
    output = []
    top = 0

    def row(parts, h):
        nonlocal top
        total = sum(w for _, _, w in parts)
        scale = min(width / total, 1.28)
        left = (width - total * scale) / 2
        for x, y, w in parts:
            output.append((x, y, w, h, left, top, scale))
            left += w * scale
        top += scale * h

    if kind == "kpi" and width < 1620:
        cuts = [0, 899, 1896] if width >= 815 else [0, 552, 1250, 1896]
        for start, end in zip(cuts, cuts[1:]):
            if start:
                top += 8
            row([(start, 0, end - start)], height)
    elif kind == "repos" and width < 1180:
        row([(0, 0, 784)], 68)
        row([(0, 68, 805)], height - 68)
        top += 9
        row([(0, 0, 213), (784, 0, 592)], 68)
        row([(0, 68, 234), (805, 68, 571)], height - 68)
    else:
        row([(0, 0, SIZES[kind][0])], height)
    return output, top
