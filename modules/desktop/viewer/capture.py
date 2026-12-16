"""Native Print Screen commands for a minimal Stean Xfce image."""

import argparse
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys

HERE = Path(__file__).resolve().parent
COMMAND = "/usr/bin/python3 -B /opt/stean/modules/desktop/viewer/capture.py"
SCOPE = (("", "screen"), ("<Alt>", "window"), ("<Shift>", "region"))


def bindings(current):
    """Keep custom operator choices, including any unrelated Print commands."""
    for modifier, mode in SCOPE:
        for clip in ("", "<Primary>"):
            name = "/commands/custom/" + clip + modifier + "Print"
            old = current.get(name, "")
            cmd = COMMAND + " " + mode + (" --clipboard" if clip else "")
            if old == cmd:
                continue
            if old and not old.startswith(COMMAND + " "):
                try:
                    argv = shlex.split(old)
                except ValueError:
                    continue
                if not argv or Path(argv[0]).name != "xfce4-screenshooter":
                    continue
            yield name, cmd


def bind():
    xf = ["xfconf-query", "-c", "xfce4-keyboard-shortcuts"]
    raw = subprocess.check_output([*xf, "-lv"], text=True, timeout=4)
    current = dict(p for line in raw.splitlines() if len(p := line.split(None, 1)) == 2)
    for name, cmd in bindings(current):
        subprocess.run(
            [*xf, "-p", name, "-n", "-t", "string", "-s", cmd], check=True, timeout=4
        )


def rectangle(first, last, width, height):
    x1, x2 = sorted(max(0, min(int(x), width)) for x in (first[0], last[0]))
    y1, y2 = sorted(max(0, min(int(y), height)) for y in (first[1], last[1]))
    if min(x2 - x1, y2 - y1) < 2:
        return None
    return x1, y1, x2 - x1, y2 - y1


def destination(folder, role, now, data):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = now.strftime("%Y-%m-%d %H-%M-%S.%f UTC")
    path = folder / f"Stean {role.title()} {stamp}.png"
    # Never replace another capture, even on repeated presses within a second.
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(data)
    return path


def gtk():
    sys.path.insert(0, str(HERE.parents[1] / "monitoring"))
    from session_capabilities import prepare_gtk

    prepare_gtk()
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkX11", "3.0")
    gi.require_foreign("cairo")
    from gi.repository import Gtk, Gdk, GLib, GdkPixbuf

    return Gtk, Gdk, GLib, GdkPixbuf


def snapshot(Gdk, window):
    if not window:
        raise ValueError("No active window")
    w, h = window.get_width(), window.get_height()
    if w < 1 or h < 1 or w * h > 20_000_000:
        raise ValueError("Unsupported capture size")
    pixels = Gdk.pixbuf_get_from_window(window, 0, 0, w, h)
    if not pixels:
        raise ValueError("Window unavailable")
    return pixels


def select_area(Gtk, Gdk, GLib, pixels):
    """Freeze once. The outline, pointer and hint never enter the result."""
    width, height = pixels.get_width(), pixels.get_height()
    panel = Gtk.Window(type=Gtk.WindowType.POPUP)
    panel.set_title("Stean Capture · Select area")
    panel.move(0, 0)
    panel.set_default_size(width, height)
    panel.add_events(
        Gdk.EventMask.BUTTON_PRESS_MASK
        | Gdk.EventMask.BUTTON_RELEASE_MASK
        | Gdk.EventMask.POINTER_MOTION_MASK
        | Gdk.EventMask.KEY_PRESS_MASK
    )
    start = box = None
    chosen = None

    def draw(_, ctx):
        Gdk.cairo_set_source_pixbuf(ctx, pixels, 0, 0)
        ctx.paint()
        ctx.set_source_rgba(0.015, 0.045, 0.09, 0.48)
        ctx.rectangle(0, 0, width, height)
        if box:
            x, y, w, h = box
            ctx.rectangle(x + w, y, -w, h)
        ctx.fill()
        if box:
            ctx.set_source_rgb(0.33, 0.78, 1)
            ctx.set_line_width(2)
            ctx.rectangle(x - 1, y - 1, w + 2, h + 2)
            ctx.stroke()
        hint = f"{w} × {h} px" if box else "Drag to capture    ·    Esc to cancel"
        ctx.select_font_face("DejaVu Sans", 0, 1)
        ctx.set_font_size(15)
        length = ctx.text_extents(hint)[2]
        ctx.set_source_rgb(0.06, 0.10, 0.15)
        ctx.rectangle((width - length) / 2 - 16, 16, length + 32, 40)
        ctx.fill()
        ctx.set_source_rgb(0.92, 0.96, 1)
        ctx.move_to((width - length) / 2, 42)
        ctx.show_text(hint)

    def gesture(_, event):
        nonlocal start, box, chosen
        if event.type == Gdk.EventType.BUTTON_PRESS:
            if event.button != 1:
                Gtk.main_quit()
                return True
            start = (event.x, event.y)
        if start:
            box = rectangle(start, (event.x, event.y), width, height)
            panel.queue_draw()
            if event.type == Gdk.EventType.BUTTON_RELEASE:
                chosen = box
                Gtk.main_quit()
        return True

    panel.connect("draw", draw)
    for action in ("button-press-event", "button-release-event", "motion-notify-event"):
        panel.connect(action, gesture)
    panel.connect(
        "key-press-event",
        lambda _, ev: Gtk.main_quit() if ev.keyval == Gdk.KEY_Escape else False,
    )
    panel.show_all()
    seat = Gdk.Display.get_default().get_default_seat()
    cursor = Gdk.Cursor.new_from_name(Gdk.Display.get_default(), "crosshair")
    status = seat.grab(
        panel.get_window(),
        Gdk.SeatCapabilities.POINTER | Gdk.SeatCapabilities.KEYBOARD,
        False,
        cursor,
        None,
        None,
        None,
    )
    if status != Gdk.GrabStatus.SUCCESS:
        panel.destroy()
        return None
    deadline = GLib.timeout_add_seconds(45, lambda: Gtk.main_quit())
    try:
        Gtk.main()
    finally:
        if GLib.MainContext.default().find_source_by_id(deadline):
            GLib.source_remove(deadline)
        seat.ungrab()
        panel.destroy()
    return pixels.new_subpixbuf(*chosen) if chosen else None


def notify(ui, role, pixels, path, clipboard, lock):
    Gtk, Gdk, GLib, Pixbuf = ui
    from tones import ACCENT, SURFACE
    from design import style, label

    w, h = pixels.get_width(), pixels.get_height()
    toast = Gtk.Window(type=Gtk.WindowType.POPUP)
    toast.set_title("Stean Capture")
    toast.set_accept_focus(False)
    toast.set_name("capture")
    bg = SURFACE.get(role, SURFACE["viewer"])
    accent = ACCENT.get(role, ACCENT["viewer"])
    style(
        toast,
        False,
        (
            f"#capture {{ background:{bg};border:1px solid {accent}; }} #capture .place {{color:{accent};font-weight:bold;}}"
        ).encode(),
    )
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14, margin=13)
    toast.add(box)
    ratio = min(114 / w, 88 / h, 1)
    scaled = pixels.scale_simple(
        max(1, int(w * ratio)), max(1, int(h * ratio)), Pixbuf.InterpType.BILINEAR
    )
    box.pack_start(Gtk.Image.new_from_pixbuf(scaled), False, False, 0)
    details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.add(details)
    details.add(label(f"{role.upper()}    /    {w} × {h} px", "place"))
    line = label(
        "Saved to Pictures / Stean Deck" if path else "Copied to clipboard", "muted"
    )
    if path:
        line.set_tooltip_text(str(path))
    details.add(line)
    buttons = Gtk.Box(spacing=6)
    details.add(buttons)
    copy = Gtk.Button(label="Copy image")
    close = Gtk.Button(label="Dismiss")
    buttons.add(copy)
    buttons.add(close)
    clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    owned = False
    owner = None
    hidden = False

    def copied(*_):
        nonlocal owned, owner
        if owned:
            return
        clip.set_image(pixels)
        clip.set_can_store(None)
        if Gdk.selection_owner_get(Gdk.Atom.intern("CLIPBOARD_MANAGER", False)):
            clip.store()
        else:
            # Retain only the latest selection until another application copies.
            owner = Gdk.selection_owner_get(Gdk.SELECTION_CLIPBOARD)
            owned = True
            clip.connect("owner-change", lost)
        line.set_text("Image copied" if not path else "Saved and copied")
        copy.set_label("Copied")
        copy.set_sensitive(False)

    def lost(*_):
        nonlocal owned
        if Gdk.selection_owner_get(Gdk.SELECTION_CLIPBOARD) != owner:
            owned = False
            if hidden:
                Gtk.main_quit()
            else:
                copy.set_label("Copy image")
                copy.set_sensitive(True)

    def dismiss(*_):
        nonlocal hidden
        if not hidden:
            hidden = True
            toast.hide()
            fcntl.flock(lock, fcntl.LOCK_UN)
            if not owned:
                Gtk.main_quit()
        return False

    copy.connect("clicked", copied)
    close.connect("clicked", dismiss)
    if clipboard:
        copied()
    box.show_all()
    _, natural = box.get_preferred_size()
    root = Gdk.get_default_root_window()
    toast.move(
        max(0, root.get_width() - natural.width - 24),
        max(0, root.get_height() - natural.height - 24),
    )
    toast.show_all()
    GLib.timeout_add(4200, dismiss)
    Gtk.main()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["bind", "screen", "window", "region"])
    parser.add_argument("--clipboard", action="store_true")
    args = parser.parse_args()
    if args.mode == "bind":
        bind()
        return
    role = socket.gethostname().split(".")[0]
    if role not in ("left", "right", "viewer", "kiosk"):
        raise SystemExit("Run inside a Stean desktop")
    run = Path(os.environ["XDG_RUNTIME_DIR"])
    with (run / "stean-capture.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        ui = gtk()
        Gtk, Gdk, GLib, _ = ui
        window = (
            Gdk.Screen.get_default().get_active_window()
            if args.mode == "window"
            else Gdk.get_default_root_window()
        )
        shot = snapshot(Gdk, window)
        if args.mode == "region":
            shot = select_area(Gtk, Gdk, GLib, shot)
            if not shot:
                return
        path = None
        if not args.clipboard:
            photos = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            folder = (
                Path(photos) if photos else Path.home() / "Pictures"
            ) / "Stean Deck"
            path = destination(
                folder,
                role,
                datetime.now(timezone.utc),
                shot.save_to_bufferv("png", [], [])[1],
            )
        notify(ui, role, shot, path, args.clipboard, lock)


if __name__ == "__main__":
    os.umask(0o077)
    main()
