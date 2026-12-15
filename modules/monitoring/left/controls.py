"""Keep frequent dashboard and usage actions reachable on a small RDP display."""

from datetime import datetime, timezone
from pathlib import Path
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design import Gtk, button, column, label, style, tone
from browsers import request
from monitor_data import health_rows
from gi.repository import GLib

BASE = Path(__file__).resolve().parent
window = Gtk.Window(title="Deck controls")
style(window, True)
window.set_default_size(158, 366)
panel = column(7, 8)
window.add(panel)
panel.pack_start(label("STEAN   /   LEFT", "eyebrow"), False, False, 0)
now = label("", "title")
panel.pack_start(now, False, False, 0)
health = label("Waiting", "muted", trim=True)
panel.pack_start(health, False, False, 0)
panel.pack_start(Gtk.Separator(), False, False, 0)
children = {}


def launch(title, args):
    if subprocess.run(["wmctrl", "-a", title]).returncode:
        if title not in children or children[title].poll() is not None:
            children[title] = subprocess.Popen(args)


def workspace(index):
    subprocess.run(["wmctrl", "-s", str(index)])


def render_readings(values):
    for n, (row, key, reading) in enumerate(stats):
        if n < len(values):
            name, value, level = values[n]
            key.set_text(name)
            reading.set_text(value)
            tone(reading, level)
            row.show_all()
        else:
            row.hide()


def layout(*_):
    width, height = window.get_size()
    feed.set_visible(width >= 170 and height >= 485)
    return False


def tick():
    stamp = datetime.now(timezone.utc)
    now.set_text(stamp.strftime("%H:%M  UTC"))
    try:
        value = json.loads(Path("/var/lib/stean-health/health.json").read_text())
        age = (stamp - datetime.fromisoformat(value["checked"])).total_seconds()
        healthy = value.get("s3") == "Verified signed object read"
        text = "S3 verified" if healthy else "S3 unavailable"
        if not 0 <= age < 120:
            text = "Stale sample"
            healthy = False
        health.set_text("●  " + text)
        health.set_tooltip_text("Last cluster check  " + value["checked"])
        tone(health, "live" if healthy else "warning")
        render_readings(health_rows(value, age))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        render_readings([])
        health.set_text("Unavailable")
        tone(health, "warning")
    for title, proc in list(children.items()):
        if proc.poll() is not None:
            del children[title]
    return True


for text, action, hint in [
    ("Kiosk", lambda _: workspace(1), "Ubuntu clock · Alt+2"),
    ("Dashboards", lambda _: request("home"), "Dashboard and health · Alt+3"),
    ("Langfuse", lambda _: request("native"), "Diagnostics and Conversations"),
    ("Homarr", lambda _: request("board"), "Stean-status board"),
    ("Resources", lambda _: workspace(3), "Conky and console density · Alt+4"),
    (
        "Devices",
        lambda _: launch("Usage by device", ["python3", str(BASE / "usage_panel.py")]),
        "Tokscale device totals",
    ),
    (
        "Local usage",
        lambda _: launch(
            "Local Codex usage",
            [
                "xfce4-terminal",
                "--disable-server",
                "--title=Local Codex usage",
                "--dynamic-title-mode=none",
                "--hide-menubar",
                "--hide-toolbar",
                "--hide-scrollbar",
                "--font=JetBrainsMono Nerd Font Mono 9",
                "--color-bg=#0b1522",
                "--color-text=#dce9f7",
                "--execute",
                "bash",
                str(BASE.parents[1] / "telemetry/local-usage.sh"),
            ],
        ),
        "Network-isolated Tokscale report",
    ),
]:
    panel.pack_start(button(text, action, hint), False, False, 0)
feed = column(7)
feed.set_margin_top(9)
feed.pack_start(Gtk.Separator(), False, False, 0)
feed.pack_start(label("TELEMETRY", "eyebrow"), False, False, 0)
feed.set_tooltip_text(
    "Queue readings show the higher fill level of Conversations and Diagnostics."
)
stats = []
for _ in range(4):
    row = Gtk.Box(spacing=6)
    key, value = label("", "muted", trim=True), label("", align=1)
    row.pack_start(key, True, True, 0)
    row.pack_end(value, False, False, 0)
    feed.pack_start(row, False, False, 0)
    stats.append((row, key, value))
feed.pack_start(
    button(
        "Cluster report", lambda _: request("report"), "Workloads, queues and storage"
    ),
    False,
    False,
    0,
)
panel.pack_start(feed, False, False, 0)
panel.pack_end(label("Alt + 1 – 4", "muted", 0.5), False, False, 0)
window.connect("configure-event", layout)
window.connect("destroy", Gtk.main_quit)
window.show_all()
layout()
tick()
GLib.timeout_add_seconds(5, tick)
Gtk.main()
