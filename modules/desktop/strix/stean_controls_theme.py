"""Presentation for the two local Strix GTK 3 panels. No host or guest actions."""

import re
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

# Match complete readings. A new reader format must remain visible verbatim,
# never be silently dropped or leave behind an earlier healthy reading.
HOST = re.compile(
    r"GUEST SERVICES \(service state, not readiness\) "
    r"Viewer (\w+) Left (\w+) Right (\w+) Kiosk (\w+) "
    r"Workspace (\w+) Switch (\w+) Capacity (\w+) "
    r"(?:(sample fresh) Root (\d+\.\d+ GiB|unknown) / Data (\d+\.\d+ GiB|unknown) "
    r"Thin (\d+\.\d+ GiB|unknown) / GPU (\d+|\?)% (\d+|\?) C "
    r"Capacity guard (no alert in sample|URGENT(?: / WARNING)?|WARNING)|stale / unavailable) "
    r"Last acceptance receipt: (\d{4}-\d{2}-\d{2}|not available) \(historical\)"
)
SESSION = re.compile(
    r"SSH (\w+) / RDP (\w+) / Display (\w+) / Viewer (OPEN|MINIMIZED|NOT FOUND)"
)
GUESTS = re.compile(
    r"EXTERNAL GUEST ACTIVITY / TURN STATE NOT MEASURED "
    r"Left · (\d+ Codex processes|status unavailable) / "
    r"Right · (\d+ Codex processes|status unavailable) "
    r"Langfuse: (HTTPS ready \(Left\)|readiness unverified) / trace readback not verified"
)
OUTPUT = re.compile(
    r"Host output (\d+%|unavailable)( · muted)? / External display brightness not controlled"
)


def styled(widget, *classes):
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def label(text, *classes):
    return styled(Gtk.Label(label=text, xalign=0), *classes)


def row(first, last):
    box = Gtk.Box(spacing=6)
    box.pack_start(first, True, True, 0)
    box.pack_end(last, False, False, 0)
    return box


def stack(*children, spacing=8):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for child in children:
        box.add(child)
    return box


def columns(*children, equal=True, spacing=14):
    box = Gtk.Box(homogeneous=equal, spacing=spacing)
    for child in children:
        box.pack_start(child, True, True, 0)
    return box


def status(value):
    tone = "good" if value in {"ACTIVE", "ON", "OPEN"} else "warn"
    if value == "FAILED":
        tone = "bad"
    if len(value) > 8:
        return label(value.capitalize(), "state", "long", tone)
    return label("●  " + value.capitalize(), "state", tone)


def raw(text):
    item = label(text, "fallback")
    item.set_line_wrap(True)
    item.set_max_width_chars(48)
    return item


def capacity(sample, root, data, thin, gpu, temperature, guard):
    heading = row(
        label("Host capacity", "section"),
        label(
            "●  Sample fresh" if sample else "Stale or unavailable",
            "state",
            "good" if sample else "warn",
        ),
    )
    if not sample:
        return styled(stack(heading), "panel")

    def reading(name, value, unit):
        value = value.removesuffix(" GiB")
        missing = value in ("unknown", "?")
        line = Gtk.Box(spacing=3, valign=Gtk.Align.CENTER)
        line.add(
            label("—" if missing else value, "number", "warn" if missing else "value")
        )
        if not missing:
            line.add(label(unit, "unit"))
        item = stack(label(name, "caption"), line, spacing=3)
        if unit == "GiB":
            item.set_size_request(84, -1)
        return item

    readings = columns(
        reading("Root free", root, "GiB"),
        reading("Data free", data, "GiB"),
        reading("Thin free", thin, "GiB"),
        reading("GPU load", gpu, "%"),
        reading("GPU temp", temperature, "°C"),
        equal=False,
    )
    tone = "bad" if "URGENT" in guard else "warn" if "WARNING" in guard else "caption"
    if guard == "no alert in sample":
        guard = guard.capitalize()
    footer = row(label("Capacity guard", "caption"), label(guard, tone))
    return styled(stack(heading, readings, styled(footer, "rule"), spacing=11), "panel")


def services(states, receipt):
    names = (
        "Viewer",
        "Left",
        "Right",
        "Kiosk",
        "Workspace",
        "Switch",
        "Capacity",
        "SSH",
        "RDP",
    )
    cells = [row(label(name), status(state)) for name, state in zip(names, states)]
    groups = [stack(*cells[index::3], spacing=6) for index in range(3)]
    for group in groups[1:]:
        styled(group, "divider")
    grid = columns(*groups, equal=False, spacing=11)
    heading = row(
        label("Service states", "section"), label("Readiness not checked", "caption")
    )
    history = row(
        label("Last acceptance receipt (historical)", "caption"),
        label(receipt, "reading"),
    )
    return styled(stack(heading, grid, styled(history, "rule"), spacing=11), "panel")


def host_view(host, session):
    match = HOST.fullmatch(" ".join(host.split()))
    access = SESSION.fullmatch(" ".join(session.split()))
    if not access:
        return raw(host)
    ssh, rdp, _, _ = access.groups()
    if not match:
        access_row = columns(
            row(label("SSH"), status(ssh)), row(label("RDP"), status(rdp))
        )
        return stack(raw(host), access_row)
    values = match.groups()
    return stack(
        capacity(*values[7:-1]),
        services((*values[:7], ssh, rdp), values[-1]),
        spacing=11,
    )


def display_view(text):
    match = SESSION.fullmatch(" ".join(text.split()))
    if not match:
        return raw(text)
    _, _, display, viewer = match.groups()

    def pair(name, value):
        box = Gtk.Box(spacing=9)
        box.add(label(name))
        box.add(status(value))
        return box

    return row(pair("Display", display), pair("Viewer window", viewer))


def guest_view(text):
    if (
        text
        == "EXTERNAL GUEST SAMPLE STALE OR UNAVAILABLE\nLeft unknown   /   Right unknown"
    ):
        return styled(
            stack(
                row(
                    label("External guest activity", "section"),
                    label("Stale or unavailable", "warn"),
                ),
                columns(
                    row(label("Left"), status("UNKNOWN")),
                    row(label("Right"), status("UNKNOWN")),
                ),
            ),
            "panel",
        )
    match = GUESTS.fullmatch(" ".join(text.split()))
    if not match:
        return raw(text)
    left, right, readiness = match.groups()

    def guest(name, count):
        if count == "status unavailable":
            value = label("Status unavailable", "warn")
        else:
            number = count.split()[0]
            value = Gtk.Box(spacing=5)
            value.add(label(number, "reading"))
            value.add(label("Codex process" if number == "1" else "Codex processes"))
        return styled(row(label(name), value), "guest-" + name.lower())

    heading = row(
        label("External guest activity", "section"),
        label("Turn state not measured", "caption"),
    )
    sides = columns(guest("Left", left), guest("Right", right))
    tone = "good" if readiness == "HTTPS ready (Left)" else "warn"
    details = row(
        label("Langfuse · " + readiness, "caption", tone),
        label("Trace readback not verified", "caption"),
    )
    return styled(stack(heading, sides, details, spacing=11), "panel")


def output_view(text):
    match = OUTPUT.fullmatch(" ".join(text.split()))
    if not match:
        return raw(text)
    level, muted = match.groups()
    if level == "unavailable":
        return row(label("Host output"), label("Unavailable", "warn"))
    meter = Gtk.ProgressBar(valign=Gtk.Align.CENTER, hexpand=True)
    meter.set_fraction(min(int(level[:-1]) / 100, 1))
    meter.get_accessible().set_name("Host output")
    if muted:
        styled(meter, "muted-output")
    value = label(
        level + ("  ·  Muted" if muted else ""), "reading", "warn" if muted else "value"
    )
    line = Gtk.Box(spacing=12, margin_top=2, margin_bottom=2)
    line.add(label("Host output"))
    line.pack_start(meter, True, True, 0)
    line.add(value)
    return line


def live(render, *sources):
    """Reuse the launcher's labels as data sources and its existing refresh timer."""
    slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    previous = None

    def refresh(*_):
        nonlocal previous
        values = tuple(source.get_text() for source in sources)
        if values != previous:
            child = render(*values)
            for old in slot.get_children():
                old.destroy()
            slot.add(child)
            child.show_all()
            previous = values

    for source in sources:
        source.connect("notify::label", refresh)
    refresh()
    return slot


def buttons(box, descriptors):
    box.set_homogeneous(True)
    icons = Gtk.IconTheme.get_for_screen(box.get_screen())
    for button, (icon, title) in zip(box.get_children(), descriptors):
        if icons.has_icon(icon):
            button.set_label(title)
            button.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
            button.set_always_show_image(True)
    return box


def apply(window, monitor, actions, audio, banner, stats, net, guests, volume):
    """Install before realization, keeping the original buttons, signals and hints."""
    screen = window.get_screen()
    visual = screen.get_rgba_visual()
    styled(window, "stean-host")
    if visual is not None:
        window.set_visual(visual)
        # Subpixel color fringes survive alpha compositing. This override is
        # process-local and leaves the desktop's LCD settings alone.
        Gtk.Settings.get_for_screen(screen).set_property("gtk-xft-rgba", "none")

    def update_backdrop(screen):
        context = window.get_style_context()
        if visual is not None and screen.is_composited():
            context.remove_class("solid")
        else:
            context.add_class("solid")

    update_backdrop(screen)
    screen.connect("composited-changed", update_backdrop)
    provider = Gtk.CssProvider()
    provider.load_from_path(str(Path(__file__).with_name("stean_controls.css")))
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    outer = window.get_child()
    for child in outer.get_children():
        outer.remove(child)
    outer.set_border_width(18)
    outer.set_spacing(11)
    window.set_default_size(530, -1)
    window.set_resizable(False)
    title = label("Stean Monitor" if monitor else "Stean Workstation", "title")
    icon = "utilities-system-monitor-symbolic" if monitor else "video-display-symbolic"
    mark = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR)
    mark.set_valign(Gtk.Align.CENTER)
    name = Gtk.Box(spacing=12)
    name.add(styled(mark, "mark"))
    name.add(stack(title, label("STRIX   /   HOST CONTROLS", "eyebrow"), spacing=2))
    badge = label("Workspace 05" if monitor else "Workspace 04", "badge")
    badge.set_valign(Gtk.Align.CENTER)
    outer.add(styled(row(name, badge), "header-line"))
    outer.add(live(host_view, stats, net))
    outer.add(live(guest_view, guests))
    outer.add(live(display_view, net))
    outer.add(
        buttons(
            actions,
            [
                ("video-display-symbolic", "Workstation"),
                ("window-minimize-symbolic", "Hide"),
                ("view-refresh-symbolic", "Refresh"),
            ],
        )
    )
    styled(actions.get_children()[0], "primary")
    outer.add(live(output_view, volume))
    outer.add(
        buttons(
            audio,
            [
                ("audio-volume-low-symbolic", "Volume down"),
                ("audio-volume-muted-symbolic", "Mute"),
                ("audio-volume-high-symbolic", "Volume up"),
            ],
        )
    )
    outer.add(
        stack(
            label("External display brightness is not controlled.", "footnote"),
            styled(banner, "footnote"),
            spacing=3,
        )
    )
