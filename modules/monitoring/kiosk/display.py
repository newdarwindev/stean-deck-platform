"""A real clock, hostname and kernel uptime on the nested Ubuntu desktop."""

from datetime import datetime, timezone
from pathlib import Path
import socket
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design import Gtk, column, label, style
from gi.repository import GLib


def uptime(seconds):
    days, seconds = divmod(int(seconds), 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return (
        f"{days}d  " if days else ""
    ) + f"{hours:02d}h  {minutes:02d}m  {seconds:02d}s"


def main():
    window = Gtk.Window(title="Stean Kiosk")
    style(
        window,
        extra=b"label.clock {font-family:'DejaVu Sans Mono';font-weight:bold;color:#f2f7ff;} label.day {font-size:15pt;}",
    )
    window.set_decorated(False)
    window.fullscreen()
    content = column(18)
    content.set_valign(Gtk.Align.CENTER)
    content.set_halign(Gtk.Align.CENTER)
    window.add(content)
    title = label("STEAN DECK     /     UBUNTU KIOSK", "eyebrow", 0.5)
    content.pack_start(title, False, False, 0)
    day = label("", "day", 0.5)
    clock = label("", "clock", 0.5)
    content.pack_start(clock, False, False, 0)
    content.pack_start(day, False, False, 0)
    content.pack_start(Gtk.Separator(), False, False, 0)
    hostname = socket.gethostname().split(".")[0]
    content.pack_start(
        label("HOST    " + hostname + "     ·     UTC", "live mono", 0.5),
        False,
        False,
        0,
    )
    running = label("", "muted mono", 0.5)
    content.pack_start(running, False, False, 0)

    def tick():
        now = datetime.now(timezone.utc)
        span = max(
            32,
            min(
                112,
                round(
                    min(
                        window.get_allocated_width() / 9,
                        window.get_allocated_height() / 6,
                    )
                ),
            ),
        )
        clock.set_markup(f'<span size="{span * 1024}">{now:%H:%M:%S}</span>')
        day.set_text(now.strftime("%A, %d %B %Y"))
        running.set_text(
            "Uptime    " + uptime(float(Path("/proc/uptime").read_text().split()[0]))
        )
        return True

    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    tick()
    GLib.timeout_add_seconds(1, tick)
    Gtk.main()


if __name__ == "__main__":
    main()
