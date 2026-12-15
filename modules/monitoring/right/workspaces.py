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
import shutil

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent))
from design import Gtk, button, label, column, style, tone
from gi.repository import GLib
from resources import density, parse, snapshot
from panel_canvas import Canvas
import conky_adapter as adapter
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
        self.last = 0
        self.stamp = 0
        self.kind = "clock"
        self.root = runtime(self.kind)
        self.ready = threading.Event()
        self.metrics = {}
        if ROLE == "left":
            picker = Gtk.ComboBoxText()
            for mode in ("auto", "compact", "expanded"):
                picker.append(mode, mode.title())
            picker.set_active(0)
            picker.set_tooltip_text("Resource density")
            picker.connect("changed", self.select_mode)
            add(toolbar, picker)
        self.row = line(body, 10)
        self.canvas = add(self.row, Canvas(self.kind), True)
        self.other = add(self.row, column(8), True)
        self.row.set_homogeneous(True)
        self.services = Card(self.other, "Guest services")
        self.info = Card(self.other, "System")
        self.live = Card(self.other, "Traffic   /   lab0")
        self.extra = Card(
            self.other,
            "Host storage reserve" if ROLE == "right" else "Storage & export queues",
        )
        self.disks = Card(self.other, "Guest block devices")
        self.tick()
        self.window.connect("configure-event", self.resized)
        GLib.timeout_add_seconds(1, self.tick)
        for worker in (self.poll, self.conky):
            threading.Thread(target=worker, daemon=True).start()

    def resized(self, *_):
        self.tick()
        return False

    def select_mode(self, combo):
        self.mode = combo.get_active_id()
        self.tick()

    def poll(self):
        native = adapter.package().desktop
        processes = native.Processes()
        while True:
            try:
                data = snapshot()
                slot_rows = []
                if ROLE == "right":
                    try:
                        slot_rows = slots(get("/snapshot"))
                    except (KeyError, TypeError, ValueError, OSError):
                        pass
                stream = adapter.resources_stream(
                    ROLE,
                    data,
                    processes.sample(),
                    native.workloads.guests() if ROLE == "right" else None,
                    storage_reading(data),
                    slot_rows,
                    time.time(),
                )
                adapter.publish(self.root, "clock", stream)
                self.ready.set()
                GLib.idle_add(self.render_snapshot, data)
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                subprocess.SubprocessError,
            ):
                self.stamp = 0
            time.sleep(7)

    def render_snapshot(self, data):
        self.stamp = time.monotonic()
        self.ready.set()
        self.metrics = data
        for card, name in (
            (self.services, "services"),
            (self.info, "info"),
            (self.disks, "disks"),
        ):
            card.update(data[name] or [("Inventory", "unavailable", "muted")])
        self.extra.update(data["extra"][-3:] if ROLE == "right" else data["extra"])
        self.tick()

    def conky(self):
        self.ready.wait(timeout=5)
        while True:
            proc = None
            try:
                cmd, env = adapter.conky(self.root, "clock")
                proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, bufsize=0)
                sample = None
                while select.select([proc.stdout], [], [], 10)[0]:
                    row = proc.stdout.readline()
                    if not row:
                        break
                    if row.startswith(b"STEAN|"):
                        sample = parse(row.decode(errors="replace"))
                    if row.startswith(b"FRAME clock") and sample:
                        frame = (self.root / "clock.png").read_bytes()
                        GLib.idle_add(self.render, sample, frame)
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
        width, height = self.window.get_size()
        mode = density(self.mode, width, height)
        if self.active != mode:
            self.active = mode
            context = self.window.get_style_context()
            (context.add_class if mode == "compact" else context.remove_class)(
                "compact"
            )
        narrow = width < 800
        direction = Gtk.Orientation.VERTICAL if narrow else Gtk.Orientation.HORIZONTAL
        if self.row.get_orientation() != direction:
            self.row.set_homogeneous(not narrow)
            self.row.set_orientation(direction)
        now = time.monotonic()
        if now - self.last > 7:
            self.indicator.set_text("Conky stale" if self.last else "Starting Conky")
            tone(self.indicator, "warning")
        elif now - self.stamp > 18:
            self.indicator.set_text("Service sample stale")
            tone(self.indicator, "warning")
        else:
            self.indicator.set_text("●  Conky   ·   " + self.active)
            tone(self.indicator, "live")
        return True

    def render(self, data, raw):
        self.canvas.load(raw)
        self.last = time.monotonic()
        self.live.update(
            [
                ("Receive", data["rx"] + "/s", "accent"),
                ("Transmit", data["tx"] + "/s", "accent"),
                ("Read", data["read"] + "/s", "muted"),
                ("Write", data["write"] + "/s", "muted"),
            ]
        )
        self.tick()


def runtime(kind):
    directory = Path(os.environ["XDG_RUNTIME_DIR"]) / ("stean-conky-" + kind)
    directory.mkdir(mode=0o700, exist_ok=True)
    return directory


def storage_reading(data):
    root = shutil.disk_usage("/")
    entries = [
        (
            "/",
            f"{root.free / 2**30:.1f}G",
            round(root.used / root.total * 100),
            "good" if root.used / root.total < 0.9 else "warning",
        )
    ]
    entries.extend((key, value, None, "muted") for key, value, level in data["disks"])
    mem = {
        k: int(v.split()[0])
        for line in Path("/proc/meminfo").read_text().splitlines()
        for k, _, v in (line.partition(":"),)
    }
    if mem.get("SwapTotal"):
        entries.append(
            (
                "Swap",
                f"{mem['SwapFree'] // 1024}M",
                round(100 * (1 - mem["SwapFree"] / mem["SwapTotal"])),
                "info",
            )
        )
    return (("Guest volumes", "info"), entries)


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
        self.inventory = add(body, Canvas("repos"))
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
                now = time.time()
                stream, height = adapter.repo_stream(
                    adapter.repo_snapshot(data, now), now
                )
                raw = adapter.frame(runtime("repos"), "repos", stream)
                GLib.idle_add(self.render, data, slots(data), raw, height)
                delay = 5
            except (
                KeyError,
                ValueError,
                OSError,
                RuntimeError,
                subprocess.SubprocessError,
            ):
                GLib.idle_add(self.stale)
                delay = min(60, delay * 2)
            time.sleep(delay)

    def stale(self):
        self.status.set_text("STALE  ·  retrying")
        tone(self.status, "warning")

    def render(self, data, slot_rows, raw, height):
        repos = sorted(data["repositories"], key=lambda r: r["pushed"], reverse=True)
        checked = [r for r in repos if r["checked"]]
        self.status.set_text(
            f"{len(checked)}/{len(repos)} checked   ·   {datetime.now(timezone.utc):%H:%M:%SZ}"
        )
        tone(self.status, "live")
        self.inventory.load(raw, height)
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
    area = window.get_display().get_monitor_at_point(0, 0).get_workarea()
    dialog.set_default_size(min(650, area.width - 50), min(480, area.height - 50))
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
    indicator.set_text("Local workflow receipts   ·   fixture")
    projects = model()
    chart = add(body, Canvas("kpi"))
    raw = adapter.frame(runtime("kpi"), "kpi", adapter.kpi_stream(projects))
    chart.load(raw)
    add(
        body,
        label("OPEN WORKFLOW RECEIPTS   /   RUN AND ATTEMPT", "eyebrow", trim=True),
    )
    for name, summary in projects.items():
        actions = line(body)
        add(actions, label(name, "live", trim=True), True)
        if not summary:
            add(actions, label("unavailable", "warning"))
            continue
        for attempt in summary["attempts"]:
            path = BASE / "fixtures" / attempt["evidence_url"]
            control(
                actions,
                f"#{attempt['run_id']}/{attempt['attempt']}   ·   {attempt['elapsed_seconds']}s  ↗",
                lambda _, p=path: receipt(window, p),
                f"Open {name} receipt  ·  {attempt['started_at']}",
            )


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
    if title in ("Engineering KPIs", "Repositories and Actions"):

        def zoom(toggle):
            expanded = toggle.get_active()
            scroll.set_policy(
                Gtk.PolicyType.AUTOMATIC if expanded else Gtk.PolicyType.NEVER,
                Gtk.PolicyType.AUTOMATIC,
            )
            body.set_size_request(1150 if expanded else -1, -1)
            toggle.set_label("Fit" if expanded else "Zoom")

        more = Gtk.ToggleButton(label="Zoom")
        more.set_tooltip_text("Enlarge chart labels and scroll horizontally")
        more.connect("toggled", zoom)
        add(top, more)
    scroll.add(body)
    if title in ("Resources", "Console resources"):
        ResourceView(window, body, top, status)
    elif title == "Repositories and Actions":
        Repositories(body, status)
    elif title == "Engineering KPIs":
        kpis(window, body, status)
    window.connect("destroy", Gtk.main_quit)
    window.set_focus_on_map(False)
    window.show_all()
    Gtk.main()


if __name__ == "__main__":
    main(sys.argv[1])
