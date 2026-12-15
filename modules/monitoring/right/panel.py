"""Adaptive Conky, repository and engineering workspaces for the retained guests."""

from datetime import datetime, timezone
import os
from pathlib import Path
import select
import socket
import subprocess
import sys
import threading
import time
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent))
from design import Gtk, button, label, column, style, tone
from gi.repository import GLib
from resources import density, parse, snapshot, tone_for
from fleet import get, slots
from kpi_data import model

ROLE = socket.gethostname().split(".")[0]


def add(parent, child, grow=False):
    parent.pack_start(child, grow, grow, 0)
    return child


def control(parent, title, callback, hint=None):
    return add(parent, button(title, callback, hint))


def line(parent, gap=8):
    return add(parent, Gtk.Box(spacing=gap))


def columns(parent, names):
    row = line(parent, 10)
    row.set_homogeneous(True)
    return [add(row, column(7), True) for _ in names]


class Card:
    """Update labels in place so scrolling and selection survive a sample."""

    def __init__(self, parent, title):
        self.box = add(parent, column(5, card=True))
        add(self.box, label(title, "eyebrow", trim=True))
        self.rows = []

    def update(self, values):
        for i, (name, value, level) in enumerate(values):
            if i == len(self.rows):
                row = line(self.box)
                a = add(row, label("", "muted", trim=True), True)
                b = add(row, label("", align=1, trim=True), True)
                row.set_homogeneous(True)
                self.rows.append((row, a, b))
            row, a, b = self.rows[i]
            for widget, text in ((a, name), (b, value)):
                if widget.get_text() != str(text):
                    widget.set_text(str(text))
                    widget.set_tooltip_text(str(text))
            tone(b, level)
            row.show_all()
        for row, _, _ in self.rows[len(values) :]:
            row.hide()


class ResourceView:
    def __init__(self, window, body, toolbar, indicator):
        self.window = window
        self.indicator = indicator
        self.mode = "auto"
        self.active = None
        self.latest = {}
        self.last = 0
        self.metrics = {}
        if ROLE == "left":
            picker = Gtk.ComboBoxText()
            for mode in ("auto", "compact", "expanded"):
                picker.append(mode, mode.title())
            picker.set_active(0)
            picker.set_tooltip_text("Resource density")
            picker.connect("changed", self.select_mode)
            add(toolbar, picker)
        clocks = columns(body, ("ny", "tbilisi"))
        self.clocks = {}
        for pane, name, tz in zip(
            clocks, ("New York", "Tbilisi"), ("America/New_York", "Asia/Tbilisi")
        ):
            row = line(pane)
            add(row, label(name.upper(), "eyebrow"))
            self.clocks[tz] = add(row, label("", "mono", 1, trim=True), True)
        self.gauges = {}
        names = ("CPU", "Memory", "Root disk")
        for pane, name in zip(columns(body, names), names):
            tile = add(pane, column(5, card=True))
            row = line(tile)
            add(row, label(name.upper(), "eyebrow"))
            pct = add(row, label("—", "metric", 1), True)
            bar = add(tile, Gtk.ProgressBar())
            subtitle = add(tile, label("Sampling…", "muted", trim=True))
            self.gauges[name] = (pct, bar, subtitle)
        first, second = columns(body, ("guest", "sources"))
        self.services = Card(first, "Guest workloads")
        self.live = Card(first, "Activity   /   lab0")
        self.disks = Card(first, "Volumes")
        self.host = Card(
            second,
            "Strix   /   Physical host"
            if ROLE == "right"
            else "Storage & export queues",
        )
        self.info = Card(second, "System")
        self.top = Card(second, "Top processes")
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)
        for worker in (self.conky, self.poll):
            threading.Thread(target=worker, daemon=True).start()

    def select_mode(self, combo):
        self.mode = combo.get_active_id()
        self.tick()

    def poll(self):
        while True:
            try:
                data = snapshot()
                GLib.idle_add(self.render_snapshot, data)
            except (
                OSError,
                TypeError,
                ValueError,
                KeyError,
                subprocess.SubprocessError,
            ):
                GLib.idle_add(self.indicator.set_text, "Service sample stale")
            time.sleep(10)

    def render_snapshot(self, data):
        self.metrics = data
        for card, name in (
            (self.services, "services"),
            (self.host, "extra"),
            (self.disks, "disks"),
        ):
            card.update(data[name] or [("Inventory", "unavailable", "muted")])
        self.render_detail()

    def conky(self):
        while True:
            proc = None
            try:
                proc = subprocess.Popen(
                    ["stdbuf", "-oL", "conky", "-c", str(BASE / "metrics.conf")],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    errors="replace",
                    bufsize=1,
                )
                while select.select([proc.stdout], [], [], 10)[0]:
                    line = proc.stdout.readline()
                    if not line:
                        break
                    if line.startswith("STEAN|"):
                        GLib.idle_add(self.render, parse(line))
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
            finally:
                if proc:
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
                    proc.stdout.close()
            time.sleep(3)

    def tick(self):
        screen = self.window.get_display().get_monitor_at_point(0, 0).get_geometry()
        mode = density(self.mode, screen.width, screen.height)
        if self.active != mode:
            self.active = mode
            context = self.window.get_style_context()
            if mode == "compact":
                context.add_class("compact")
            else:
                context.remove_class("compact")
            self.render_detail()
        now = datetime.now(timezone.utc)
        for tz, widget in self.clocks.items():
            widget.set_text(
                now.astimezone(ZoneInfo(tz)).strftime("%a %d %b   %H:%M:%S")
            )
        if time.monotonic() - self.last > 7:
            self.indicator.set_text("Conky stale" if self.last else "Starting Conky")
            tone(self.indicator, "warning")
        return True

    def render(self, data):
        self.last = time.monotonic()
        self.latest = data
        self.indicator.set_text("●  Conky   ·   " + self.active)
        tone(self.indicator, "live")
        for name, key, subtitle in (
            ("CPU", "cpu", "Load   " + data["load"]),
            ("Memory", "mem", data["used"] + " / " + data["total"]),
            ("Root disk", "disk", data["free"] + " free"),
        ):
            pct, bar, hint = self.gauges[name]
            pct.set_text(f"{data[key]}%")
            bar.set_fraction(data[key] / 100)
            level = tone_for(data[key], 90 if key == "disk" else 80)
            tone(bar, level)
            tone(pct, level)
            hint.set_text(subtitle)
            hint.set_tooltip_text(subtitle)
        self.render_detail()

    def render_detail(self):
        data = self.latest
        if not data:
            return
        self.live.update(
            [
                ("Receive", data["rx"] + "/s", "accent"),
                ("Transmit", data["tx"] + "/s", "accent"),
                ("Disk read", data["read"] + "/s", "muted"),
                ("Disk write", data["write"] + "/s", "muted"),
            ]
        )
        extra = [
            ("Uptime", data["uptime"], "accent"),
            ("Processes", f"{data['procs']}  ·  {data['running']} running", "muted"),
        ]
        if self.active == "expanded":
            extra.append(("Kernel", os.uname().release, "muted"))
        self.info.update(extra + self.metrics.get("info", []))
        rows = [
            (data["top"], data["top_cpu"] + "% CPU", "accent"),
            (data["resident"], data["rss"] + " RSS", "live"),
        ]
        if self.active == "expanded":
            rows.extend(
                [
                    (data["next"], data["next_cpu"] + "% CPU", "accent"),
                    (data["secondary"], data["rss2"] + " RSS", "live"),
                ]
            )
        self.top.update(rows)


class Repositories:
    def __init__(self, body, indicator):
        self.status = indicator
        add(
            body,
            label(
                "Local fixture   ·   Repository and runner history",
                "muted",
                trim=True,
            ),
        )
        self.inventory = Card(body, "Repository inventory")
        a, b = columns(body, ("jobs", "resources"))
        self.jobs = Card(a, "Job records   /   replay")
        self.slots = Card(b, "Guest slot attribution")
        self.runners = Card(b, "Registered runners   /   replay")
        self.tips = Card(body, "Latest commits   /   replay")
        threading.Thread(target=self.poll, daemon=True).start()

    def poll(self):
        delay = 5
        while True:
            try:
                data = get("/snapshot")
                GLib.idle_add(self.render, data, slots(data))
                delay = 5
            except (KeyError, ValueError, OSError):
                GLib.idle_add(self.stale)
                delay = min(60, delay * 2)
            time.sleep(delay)

    def stale(self):
        self.status.set_text("STALE  ·  retrying")
        tone(self.status, "warning")

    def render(self, data, slot_rows):
        repos = sorted(data["repositories"], key=lambda r: r["pushed"], reverse=True)
        checked = [r for r in repos if r["checked"]]
        self.status.set_text(
            f"{len(checked)}/{len(repos)} checked   ·   {datetime.now(timezone.utc):%H:%M:%SZ}"
        )
        tone(self.status, "live")
        self.inventory.update(
            [
                (
                    r["name"] + "    " + r["pushed"][:16].replace("T", " "),
                    f"{r['prs']} PR{'s' if r['prs'] != 1 else ''}   ·   {r['issues']} issue{'s' if r['issues'] != 1 else ''}   ·   {r['branch']}"
                    if r["checked"]
                    else "unavailable",
                    "live" if r["checked"] else "warning",
                )
                for r in repos
            ]
        )
        self.tips.update(
            [
                (r["name"] + "   ·   " + r["sha"][:8], r["subject"], "accent")
                for r in checked
            ]
        )
        now = time.time()
        jobs = []
        for job in data["jobs"]:
            duration = max(0, int(now - job["started"]))
            age = max(0, int(now - job["observed"]))
            done = job["status"] == "completed"
            status = job["conclusion"] if done else "in progress"
            jobs.append(
                (
                    f"{job['name']}  {job['run_id']}/{job['run_attempt']}",
                    status,
                    "live" if done else "accent",
                )
            )
            jobs.append(
                (
                    job["step"],
                    f"{duration} / {job['timeout']} s",
                    "warning" if duration >= job["timeout"] * 0.9 else "muted",
                )
            )
            jobs.append(
                (
                    job["repository"],
                    f"stale  ·  {age}s" if age > 45 else f"checked  ·  {age}s",
                    "warning" if age > 45 else "muted",
                )
            )
        self.jobs.update(jobs)
        self.slots.update(
            [
                (
                    value.split(" · ")[0],
                    " · ".join(value.split(" · ")[1:]),
                    "warning"
                    if "unverified" in value or "unavailable" in value
                    else "live",
                )
                for value in slot_rows
            ]
        )
        self.runners.update(
            [
                (
                    r["name"],
                    r["status"],
                    "live" if r["status"] in ("idle", "busy") else "muted",
                )
                for r in data["runners"]
            ]
        )


def receipt(window, path):
    if path.parent != BASE / "fixtures" or path.suffix != ".json":
        return
    dialog = Gtk.Dialog(title="Workflow receipt", transient_for=window, modal=True)
    dialog.set_default_size(
        min(650, window.get_screen().get_width() - 50),
        min(480, window.get_screen().get_height() - 50),
    )
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    scroll = Gtk.ScrolledWindow()
    body = Gtk.TextView(
        editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR
    )
    body.set_left_margin(10)
    body.set_top_margin(10)
    body.get_buffer().set_text(path.read_text())
    scroll.add(body)
    dialog.get_content_area().pack_start(scroll, True, True, 0)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def kpis(window, body, indicator):
    indicator.set_text("Local receipts   ·   fixture")
    projects = model()
    for parent, (name, summary) in zip(columns(body, projects), projects.items()):
        if not summary:
            add(parent, label(name + "   ·   unavailable", "warning"))
            continue
        attempts = summary["attempts"]
        latest = attempts[-1]
        add(parent, label(name, "title", trim=True))
        add(
            parent,
            label(
                f"PR #{summary['pr']['number']}  ·  {latest['checked_out_sha'][:8]}  ·  {latest['status']}",
                "live",
            ),
        )
        totals = summary["changes"][-1]["totals"] if summary.get("changes") else {}
        items = []
        if totals:
            for k in ("added", "removed", "files"):
                items.append(sum(row[k] for row in totals.values()))
        current = Card(parent, "Change & test results")
        tests = latest.get("tests") or {}
        coverage = latest.get("coverage") or {}
        passed = tests.get("outcomes", {}).get("passed")
        current.update(
            [
                (
                    "Changed lines",
                    f"+{items[0]}   −{items[1]}" if items else "unavailable",
                    "accent",
                ),
                ("Files", str(items[2]) if items else "unavailable", "muted"),
                (
                    "Tests passed",
                    f"{passed} of {tests.get('discovered')}"
                    if passed is not None
                    else "unavailable",
                    "live",
                ),
                (
                    "Coverage",
                    f"{coverage['covered']} of {coverage['eligible']} lines"
                    if coverage
                    else "unavailable",
                    "muted",
                ),
            ]
        )
        trend = Card(parent, "CI timing   /   seconds")
        groups = summary["months"][latest["started_at"][:7]]["groups"]
        cohort = next(
            (g for g in groups if g["outcome"] == latest["status"] and g.get("n")), None
        )
        rows = [
            ("Workflow", f"{latest['elapsed_seconds']} s", "live"),
            ("Queue", f"{latest['jobs'][0]['wait_seconds']} s", "muted"),
            ("Job span", f"{latest['job_span_seconds']} s", "muted"),
        ]
        if cohort:
            rows.extend(
                [
                    (
                        "p50   /   p90   /   p95",
                        f"{cohort['p50']:g}   /   {cohort['p90']:g}   /   {cohort['p95']:g}",
                        "accent",
                    ),
                    (
                        "Full samples",
                        f"{cohort['n']}   ·   {cohort['missing']} missing",
                        "muted",
                    ),
                ]
            )
        trend.update(rows)
        history = add(parent, column(8, card=True))
        add(history, label("WORKFLOW RECEIPTS", "eyebrow"))
        high = max((a["elapsed_seconds"] or 0 for a in attempts), default=1) or 1
        for attempt in attempts:
            row = line(history)
            path = BASE / "fixtures" / attempt["evidence_url"]
            text = f"Run {attempt['run_id']} / {attempt['attempt']} ↗"
            control(
                row,
                text,
                lambda _, p=path: receipt(window, p),
                "Open the source receipt",
            )
            bar = add(row, Gtk.ProgressBar(), True)
            bar.set_valign(Gtk.Align.CENTER)
            bar.set_fraction((attempt["elapsed_seconds"] or 0) / high)
            add(row, label(f"{attempt['elapsed_seconds']} s", "mono"))


def main(title):
    window = Gtk.Window(title=title)
    style(window, True)
    window.set_default_size(600, 460)
    wrap = column(8, 12)
    window.add(wrap)
    top = line(wrap)
    caption = "Repositories" if title == "Repositories and Actions" else title
    add(top, label(caption, "title"))
    status = add(top, label("", "muted", 1, trim=True), True)
    if ROLE == "right":
        for n, name in enumerate(("Observe", "Resources", "Repositories", "KPIs")):
            if name != caption and not (name == "KPIs" and title == "Engineering KPIs"):
                control(
                    top,
                    name,
                    lambda _, i=n: subprocess.run(["wmctrl", "-s", str(i)]),
                    f"Alt+{n + 1}",
                )
    else:
        control(top, "‹ Monitor", lambda _: subprocess.run(["wmctrl", "-s", "0"]))
    scroll = add(wrap, Gtk.ScrolledWindow(), True)
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    body = column(11)
    scroll.add(body)
    if title in ("Resources", "Console resources"):
        ResourceView(window, body, top, status)
    elif title == "Repositories and Actions":
        Repositories(body, status)
    elif title == "Engineering KPIs":
        kpis(window, body, status)
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main(sys.argv[1])
