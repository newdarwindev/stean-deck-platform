"""Render the protected Tokscale device API in the local operator desktop."""

import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = "https://localhost:8445"
DEVICES = "/api/users/stean-fixture/devices"
READER = Path.home() / ".config/stean/usage-reader"
COUNTERS = ("totalTokens", "inputTokens", "outputTokens", "activeDays")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def device_rows():
    auth = base64.b64encode(b"usage-reader:" + READER.read_bytes()).decode()
    request = Request(ROOT + DEVICES, headers={"Authorization": "Basic " + auth})
    with build_opener(ProxyHandler({}), NoRedirect()).open(
        request, timeout=6
    ) as response:
        data = json.load(response)
    if data["user"]["username"] != "stean-fixture":
        raise ValueError("Unexpected Tokscale usage profile")
    return [
        {
            "name": row["displayName"],
            **{key: int(row[key]) for key in COUNTERS},
            "lastSubmittedAt": row["lastSubmittedAt"],
        }
        for row in data["devices"]
    ]


def timestamp(value):
    if value is None:
        return ""
    return (
        datetime.fromisoformat(value)
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%d %H:%M")
    )


def desktop():
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from design import label, style, tone

    headers = (
        "Device",
        "Total tokens",
        "Input",
        "Output",
        "Active days",
        "Submitted · UTC",
    )
    window = Gtk.Window(title="Usage by device")
    style(window, compact=True)
    window.set_focus_on_map(True)
    screen = window.get_display().get_monitor_at_point(0, 0).get_workarea()
    window.set_default_size(min(760, screen.width - 40), min(270, screen.height - 32))
    window.set_position(Gtk.WindowPosition.CENTER)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
    window.add(box)
    stripe = Gtk.Box(spacing=8)
    stripe.pack_start(label("Tokscale   /   Usage by device", "title"), True, True, 0)
    dismiss = Gtk.Button(label="Close")
    dismiss.connect("clicked", lambda *_: window.destroy())
    stripe.pack_end(dismiss, False, False, 0)
    box.pack_start(stripe, False, False, 0)
    status = label("Connecting to Tokscale", "muted")
    box.pack_start(status, False, False, 0)
    store = Gtk.ListStore(*([str] * len(headers)))
    view = Gtk.TreeView(model=store)
    for index, header in enumerate(headers):
        cell = Gtk.CellRendererText(xalign=1.0 if 1 <= index <= 4 else 0.0)
        column = Gtk.TreeViewColumn(header, cell, text=index)
        column.set_expand(index in (0, 5))
        view.append_column(column)
    scroll = Gtk.ScrolledWindow()
    scroll.add(view)
    box.pack_start(scroll, True, True, 0)
    busy = False
    last = None

    def display(rows):
        nonlocal busy, last
        busy = False
        if rows is None:
            tone(status, "warning")
            status.set_text(f"Stale · {last}" if last else "Tokscale unavailable")
            return False
        last = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
        tone(status, "live")
        status.set_text(
            f"{len(rows)} devices   ·   {sum(r['totalTokens'] for r in rows):,} tokens   ·   {last}"
            if rows
            else "No devices have submitted usage"
        )
        store.clear()
        for row in rows:
            store.append(
                [
                    row["name"],
                    *(f"{row[key]:,}" for key in COUNTERS),
                    timestamp(row["lastSubmittedAt"]),
                ]
            )
        return False

    def collect():
        try:
            rows = device_rows()
        except (OSError, ValueError, KeyError, TypeError):
            rows = None
        GLib.idle_add(display, rows)

    def refresh():
        nonlocal busy
        if not busy:
            busy = True
            threading.Thread(target=collect, daemon=True).start()
        return True

    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    refresh()
    GLib.timeout_add_seconds(30, refresh)
    Gtk.main()


if __name__ == "__main__":
    if sys.argv[1:] == ["--json"]:
        print(json.dumps(device_rows()))
    else:
        desktop()
