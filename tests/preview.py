"""Render synthetic reference inputs with the actual desktop code on an isolated X server."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCREEN = ROOT / "modules/monitoring"
sys.path[:0] = [
    str(SCREEN / "left"),
    str(SCREEN / "right"),
    str(SCREEN),
    str(ROOT / "modules/desktop/viewer"),
]


def activity():
    import observations as app

    class Project:
        def __init__(self, file):
            self.project = (
                "conversations" if file == "monitor.json" else Path(file).stem
            )
            self.trace_url = (
                "https://localhost:8443/project/" + self.project + "/traces"
            )

        def inventory(self):
            return {
                "codex-cli-direct": {
                    "traces": set(range(24)),
                    "latest": "2026-12-15T18:20:00+00:00",
                }
            }

        def observations(self, env, **filters):
            rows = []
            for i, record in enumerate(
                (ROOT / "modules/telemetry/mock_fixtures.jsonl")
                .read_text()
                .splitlines()[:20]
            ):
                card = json.loads(record)
                stamp = datetime(2026, 12, 15, 18, 20, tzinfo=timezone.utc) - timedelta(
                    minutes=i * 2
                )
                role = "left" if i % 3 else "right"
                root = dict(
                    projectId=self.project,
                    id=str(i),
                    traceId=f"trace{i}",
                    startTime=stamp.isoformat(),
                    isRootObservation=True,
                    type="SPAN",
                    level="DEFAULT",
                    traceName="Codex Turn",
                    totalUsage=12 + i,
                    name="Codex Turn",
                    environment=env,
                    input=card["id"].replace("-", " ").capitalize(),
                    output=card["reply"],
                    metadata={
                        "codex.host": role,
                        "codex.step_index": 1,
                        "codex.reasoning_effort": "low",
                    },
                )
                tool = dict(
                    root,
                    id="t" + str(i),
                    isRootObservation=False,
                    parentObservationId=str(i),
                    type="TOOL",
                    name="read_file",
                    input={"id": card["id"]},
                    output=card["tool_output"],
                )
                rows.extend([root, tool])
            return rows

    app.Project = Project
    now = int(datetime.now(timezone.utc).timestamp())
    end = now // 300 * 300
    app.GRAPHS = Path.home() / "graphs"
    app.GRAPHS.mkdir()
    app.HEALTH = Path.home() / "health.json"
    app.HEALTH.write_text(
        json.dumps(
            {
                "services": dict(
                    time=datetime.now(timezone.utc).isoformat(),
                    health=["", 200],
                    ready=["", 200],
                    workloads=[["Worker", 0, 0, 1, 1]],
                    collector="Server available",
                    containers=[],
                )
            }
        )
    )
    for name, rows in (
        (
            "threads",
            [
                dict(
                    host=host,
                    model="demo",
                    project="demo",
                    thread=host + "-demo",
                    observations=(n * 3 + i) % 5 + 1,
                    latest=now - n * 10,
                    bucket=now // 10 * 10 - n * 10,
                )
                for i, host in enumerate(("left", "right"))
                for n in range(i, 30, 2)
            ],
        ),
        (
            "history",
            [
                dict(bucket=end - (n + 1) * 300, host=host, traces=(n * 7 + i) % 9 + 1)
                for i, host in enumerate(("left", "right"))
                for n in range(72)
            ],
        ),
    ):
        (app.GRAPHS / (name + ".json")).write_text(
            json.dumps(
                dict(
                    rows=rows,
                    checked=now,
                    end=now if name == "threads" else end,
                    status="OK",
                )
            )
        )
    app.CONFIG.mkdir(parents=True)
    for file, _name in app.CATALOG:
        (app.CONFIG / file).touch()
    pane = app.Pane()
    if not pane.stop.is_set():
        app.Gtk.main()


def panel(name):
    import workspaces as app

    app.ROLE = "right"
    import time

    if name == "Resources":

        def sample(view):
            values = {
                "services": [
                    ("K3s node", "Ready", "live"),
                    ("Pods", "5 / 5 ready", "live"),
                    ("Nested QEMU", "2", "accent"),
                    ("Active slots", "2", "accent"),
                    ("Docker", "1 running", "live"),
                    ("Rootless Podman", "1 running", "live"),
                ],
                "disks": [
                    ("vda   96 GiB", "/", "muted"),
                    ("sr0", "unmounted", "muted"),
                ],
                "info": [
                    ("Memory available", "688 MiB", "live"),
                    ("CPU sensor", "unavailable", "muted"),
                    ("SMART", "unavailable", "muted"),
                    ("USB devices", "0", "muted"),
                ],
                "extra": [
                    ("Runspindle VMs", "2", "accent"),
                    ("GPU", "24%  ·  67°C", "live"),
                    ("VRAM", "428 / 8,192 MiB", "muted"),
                    ("Thin pool", "56.1% used", "live"),
                    ("Host root", "42 GiB free", "live"),
                    ("Stean volume", "118 GiB free", "live"),
                    ("Pool reserve", "286 GiB free", "live"),
                ],
            }
            app.GLib.idle_add(view.render_snapshot, values)
            line = "STEAN|24|68|1.5 GiB|2.2 GiB|16|79 GiB|96 GiB|2h 18m|0.25 0.10 0.15|221|3|816 KiB|42 KiB|1 MiB|8 KiB|k3s-server|4.0|k3s-server|420 MiB|python3|2.3|qemu-system|158 MiB"
            values.update(docker=["fixture"], pods=[5, 5])
            now = time.time()
            processes = (
                221,
                3,
                [(4, "k3s-server"), (2.3, "python3"), (1, "Xorg")],
                [
                    (420 * 2**20, "k3s-server"),
                    (158 * 2**20, "qemu-system"),
                    (44 * 2**20, "podman"),
                ],
            )
            stream = app.adapter.resources_stream(
                "right",
                values,
                processes,
                [("fixture", 127, 161792, False), ("test", 134, 132000, False)],
                (
                    ("Guest volumes", "info"),
                    [("/", "79 GiB", 16, "good"), ("Swap", "434M", 43, "info")],
                ),
                [
                    "Slot 0 · assigned · Validation",
                    "Slot 1 · completed · Camera CI",
                    "Slot 2 · unverified association",
                ],
                now,
            )
            lua = Path(__file__).with_name("preview-conky.lua")
            raw = app.adapter.frame(view.root, "clock", stream, lua)
            app.GLib.idle_add(view.render, app.parse(line), raw)

        app.ResourceView.conky = sample
        app.ResourceView.poll = lambda _: None
    elif name == "Repositories and Actions":
        data = json.loads((SCREEN / "right/fixtures/fleet.json").read_text())
        for job in data["jobs"]:
            job["observed"] = time.time() - job["sample_age"]
            job["started"] = time.time() - job["elapsed"]
        app.get = lambda _: data
        app.slots = lambda _: [
            "Slot 0 · assigned · Validation",
            "Slot 1 · completed · Camera CI",
            "Slot 2 · unverified association",
        ]
    app.main(name)


def workbench(state):
    import terminal
    import workbench_monitor as monitor
    import header

    monitor.WRAPPER = f"python3 {Path(__file__).resolve()} prompt"
    monitor.setup()
    data = dict(
        cpu=18,
        memory=62,
        totalMiB=6520,
        usedMiB=4042,
        availableMiB=2478,
        disk=23,
        freeGiB=92,
        temperature=None,
        node=True,
        pods=[15, 15],
        langfuse=True,
    )
    right = dict(
        data,
        cpu=35,
        memory=70,
        totalMiB=2200,
        usedMiB=1540,
        availableMiB=660,
        pods=[5, 5],
        docker=["demo"],
        podman=["demo"],
        qemu=2,
        slots=2,
        host=dict(gpu=dict(load=14), cpuTemperature=60, runnerVMs=1),
    )
    import gi

    gi.require_version("GLib", "2.0")
    from gi.repository import GLib

    def measure():
        rows = monitor.panes()
        columns = {row[4]: int(row[1]) for row in rows}
        for pane, role, values in [("0", "left", data), ("1", "right", right)]:
            title = "Codex · Review observations" if role == "left" else ""
            age = (
                {"pending": None, "stale": 19, "offline": 40}.get(state, 2)
                if pane == "1"
                else 3
            )
            if pane == "1" and state == "warning":
                values["cpu"] = 83
                values["memory"] = 96
            heading = header.heading(
                role,
                columns[role],
                values if age is not None else None,
                age,
                2,
                title,
                connected=pane == "0" or state != "offline",
                recovered=pane == "1" and state == "back",
                polling=state == "pending",
            )
            monitor.tmux(
                "set",
                "-p",
                "-t",
                monitor.WINDOW + "." + pane,
                "@remote_header",
                heading,
            )
        status = header.footer(
            sum(columns.values()) + 1,
            dict(left=data, right=right),
            dict(left=True, right=state in ("live", "back", "warning")),
        )
        monitor.tmux("set", "-t", monitor.SESSION, "status-format[0]", status)
        return True

    measure()
    GLib.timeout_add(180, measure)
    terminal.main()


def prompt(role):
    import time

    if role == "left":
        text = "observations   /   Conversations\n\n  18:20:01   Read exhibit card       12 in    4 out\n  18:20:02   Saved reply             12 in    4 out"
    else:
        text = "kubectl get pods\n\n  NAME                        READY     STATUS\n  runner-observer-fixture       1/1      Running"
    print(
        f"\n \033[92moperator\033[90m@\033[96m{role}  \033[37m~ \033[96m❯ \033[0m"
        + text
        + f"\n\n \033[92moperator\033[90m@\033[96m{role}  \033[37m~ \033[96m❯ \033[0m",
        end="",
        flush=True,
    )
    time.sleep(30)


def main():
    if sys.argv[1] == "prompt":
        prompt(sys.argv[2])
        return
    # Never use an operator's real tmux socket, credential directory or XDG bus.
    with tempfile.TemporaryDirectory(prefix="stean-preview-") as private:
        os.environ.update(
            HOME=private,
            TMUX_TMPDIR=private,
            XDG_RUNTIME_DIR=private,
            XDG_CONFIG_HOME=private + "/.config",
        )
        os.environ.pop("TMUX", None)
        if sys.argv[1] == "Workstation":
            try:
                workbench(sys.argv[2])
            finally:
                subprocess.run(["tmux", "kill-server"], stderr=subprocess.DEVNULL)
        elif sys.argv[1] == "Langfuse Monitor":
            activity()
        elif sys.argv[1] in {
            "Resources",
            "Repositories and Actions",
            "Engineering KPIs",
        }:
            panel(sys.argv[1])
        else:
            raise ValueError("Unknown preview")


if __name__ == "__main__":
    main()
