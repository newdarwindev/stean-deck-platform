"""Publish only project-level activity and local device totals for the Homarr embed."""

from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from observations_api import Project


def publish(dest):
    def rows(values):
        return "".join(
            "<tr>" + "".join("<td>" + escape(str(v)) + "</td>" for v in row) + "</tr>"
            for row in values
        )

    activity = []
    for file in ("monitor.json", "archive.json"):
        config = Path("/home/operator/.config/stean") / file
        try:
            project = Project(config)
            for env, item in project.inventory().items():
                activity.append(
                    (project.project, env, len(item["traces"]), item["latest"])
                )
        except (OSError, ValueError, KeyError):
            activity.append((file, "Unavailable", "—", "—"))
    try:
        sql = """SELECT coalesce(nullif(d.display_name,''), left(d.device_key,8)),sum(b.tokens),
               max(b.date) FROM daily_breakdown b JOIN submitted_devices d ON d.id=b.submitted_device_id
               JOIN users u ON u.id=d.user_id WHERE u.username='stean-fixture' GROUP BY d.id ORDER BY 1"""
        records = subprocess.check_output(
            [
                "kubectl",
                "-n",
                "stean",
                "exec",
                "sts/tokscale-postgres",
                "--",
                "psql",
                "-U",
                "tokscale",
                "-At",
                "-F",
                "\t",
                "-c",
                sql,
            ],
            text=True,
            timeout=8,
        )
        devices = [line.split("\t") for line in records.splitlines()]
    except (OSError, subprocess.SubprocessError):
        devices = [("Unavailable", "—", "—")]
    fleet = json.loads(
        (Path(__file__).resolve().parents[1] / "right/fixtures/fleet.json").read_text()
    )
    repository_rows = [
        (
            r["name"],
            r["prs"] if r["checked"] else "Unknown",
            r["issues"] if r["checked"] else "Unknown",
        )
        for r in sorted(fleet["repositories"], key=lambda r: r["pushed"], reverse=True)
    ]
    sections = [
        (
            "Observed sessions and historical traces",
            ("Project", "Environment", "Traces", "Latest UTC"),
            activity,
        ),
        (
            "Tokscale · synthetic device usage",
            ("Device", "Tokens", "Last date"),
            devices,
        ),
        (
            "Repositories · local fixture",
            ("Repository", "Open PRs", "Issues"),
            repository_rows,
        ),
        (
            "Runners · local fixture",
            ("Runner", "Registration"),
            [(r["name"], r["status"]) for r in fleet["runners"]],
        ),
    ]
    html = "<meta charset=utf-8><meta http-equiv=refresh content=30><title>Deck overview</title><style>body{color:#edf3fc;background:#101923;font:15px sans-serif}h2,a{color:#67dfff}th,td{text-align:left;padding:4px 12px 4px 0}table{border-collapse:collapse}</style><h1>Deck overview</h1>"
    for name, columns, data in sections:
        html += (
            f"<h2>{name}</h2><table><tr>"
            + "".join("<th>" + c + "</th>" for c in columns)
            + "</tr>"
            + rows(data)
            + "</table>"
        )
    html += "<p>Updated " + datetime.now(timezone.utc).isoformat() + "</p>"
    dest.mkdir(mode=0o755, parents=True, exist_ok=True)
    dest.chmod(0o755)
    tmp = dest / "overview.new"
    tmp.write_text(html)
    tmp.chmod(0o644)
    tmp.replace(dest / "overview.html")
