"""A cell-aligned, DPI-aware VTE client for the persistent viewer tmux server."""

import os
from pathlib import Path


def font_points(width, height, offset=0):
    if width < 1450 or height < 240:
        size = 9.5
    elif width < 1740 or height < 280:
        size = 10
    elif width < 2180:
        size = 14 if height >= 308 else 13
    elif width < 3000:
        size = 15
    else:
        size = 16
    return max(8, min(20, size + offset))


def main():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Vte", "2.91")
    from gi.repository import Gdk, GLib, Gtk, Pango, Vte

    def color(value):
        entry = Gdk.RGBA()
        entry.parse("#" + value)
        return entry

    window = Gtk.Window(title="SSH Workbench")
    # Match the terminal selector understood by the shared Lima tiler.
    window.set_wmclass("xfce4-terminal", "Xfce4-terminal")
    window.set_default_size(1200, 260)
    window.set_focus_on_map(False)
    term = Vte.Terminal()
    window.add(term)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    window, vte-terminal { background: #191b25; }
    vte-terminal { padding: 5px 9px; }
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
    palette = "19283c ff8698 74e2bb f7c976 68bbff c3a7fc 64dbeb b7c8d9 748da9 ffabb5 9df0c4 ffde9b 9fd1ff d7c0ff 9defff f0f6fc"
    term.set_colors(
        color("dce8f6"), color("191b25"), [color(c) for c in palette.split()]
    )
    term.set_color_cursor(color("53c6ff"))
    term.set_color_highlight(color("235578"))
    term.set_scroll_on_keystroke(True)
    term.set_scrollback_lines(3000)
    term.set_mouse_autohide(True)
    term.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
    font_size = None
    offset = 0

    def scale(_widget, rect):
        nonlocal font_size
        points = font_points(rect.width, rect.height, offset)
        if points == font_size:
            return
        font_size = points
        family = (
            "JetBrainsMono Nerd Font Mono"
            if Path(
                "/usr/local/share/fonts/stean/JetBrainsMonoNerdFontMono-Regular.ttf"
            ).exists()
            else "DejaVu Sans Mono"
        )
        term.set_font(Pango.FontDescription.from_string(f"{family} {points}"))

    def keypress(_widget, event):
        nonlocal offset
        if not event.state & Gdk.ModifierType.CONTROL_MASK:
            return False
        if event.keyval in (Gdk.KEY_plus, Gdk.KEY_equal, Gdk.KEY_minus, Gdk.KEY_0):
            offset = (
                0
                if event.keyval == Gdk.KEY_0
                else max(
                    -5, min(6, offset + (-1 if event.keyval == Gdk.KEY_minus else 1))
                )
            )
            scale(window, window.get_allocation())
            return True
        if event.state & Gdk.ModifierType.SHIFT_MASK:
            if event.keyval == Gdk.KEY_C:
                term.copy_clipboard_format(Vte.Format.TEXT)
                return True
            if event.keyval == Gdk.KEY_V:
                term.paste_clipboard()
                return True
        return False

    def spawned(_terminal, _pid, error, *args):
        if error:
            Gtk.main_quit()

    window.connect("destroy", lambda *_: Gtk.main_quit())
    window.connect("size-allocate", scale)
    term.connect("key-press-event", keypress)
    term.connect("child-exited", lambda *_: window.destroy())
    term.spawn_async(
        Vte.PtyFlags.DEFAULT,
        os.path.expanduser("~"),
        ["/usr/bin/tmux", "-u", "attach-session", "-t", "=remote-ssh"],
        ["TERM=xterm-256color", "COLORTERM=truecolor"],
        GLib.SpawnFlags.DEFAULT,
        None,
        None,
        -1,
        None,
        spawned,
        None,
    )
    window.show_all()
    term.grab_focus()
    Gtk.main()


if __name__ == "__main__":
    main()
