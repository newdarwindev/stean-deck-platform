"""DPI-aware VTE windows shared by the viewer and managed guest terminals."""

import os
from pathlib import Path
import socket
from tones import ACCENT, CANVAS, TEXT, FOCUS


def font_points(width, height, offset=0):
    if width < 1450 or height < 240:
        size = 9.5
    elif width < 1740 or height < 280:
        size = 10
    elif width < 2180:
        # A 28% panel must leave room for Codex's composer, footer and reply.
        size = 12 if height >= 326 else 11
    elif width < 3000:
        size = 14 if height >= 400 else 12
    else:
        size = 16
    return max(8, min(20, size + offset))


def run(
    title,
    command,
    font,
    size,
    background=CANVAS[1:],
    foreground=TEXT[1:],
    *,
    focus=False,
    padding=(5, 9),
    fullscreen=False,
):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Vte", "2.91")
    from gi.repository import Gdk, GLib, Gtk, Pango, Vte

    def color(value):
        entry = Gdk.RGBA()
        entry.parse("#" + value)
        return entry

    # Set both components of WM_CLASS before the first window is created.
    GLib.set_prgname("xfce4-terminal")
    Gdk.set_program_class("Xfce4-terminal")
    window = Gtk.Window(title=title)
    window.set_default_size(*size)
    window.set_focus_on_map(focus)
    term = Vte.Terminal()
    window.add(term)
    css = Gtk.CssProvider()
    css.load_from_data(
        (
            "window, vte-terminal { background: #%s; } "
            "vte-terminal { padding: %dpx %dpx; }" % (background, *padding)
        ).encode("ascii")
    )
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 600)
    palette = "19283c ff8698 74e2bb f7c976 68bbff c3a7fc 64dbeb b7c8d9 748da9 ffabb5 9df0c4 ffde9b 9fd1ff d7c0ff 9defff f0f6fc"
    term.set_colors(
        color(foreground), color(background), [color(c) for c in palette.split()]
    )
    accent = ACCENT.get(socket.gethostname().split(".")[0], FOCUS)
    term.set_color_cursor(color(accent[1:]))
    term.set_color_highlight(color("235578"))
    term.set_scroll_on_keystroke(True)
    term.set_scrollback_lines(3000)
    term.set_mouse_autohide(True)
    term.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
    font_size = None
    offset = 0

    def scale(_widget, rect):
        nonlocal font_size
        family, points = font(rect.width, rect.height, offset)
        if points == font_size:
            return
        font_size = points
        term.set_font(Pango.FontDescription.from_string(f"{family} {points}"))

    def keypress(_widget, event):
        nonlocal offset
        if (
            fullscreen
            and event.keyval == Gdk.KEY_F11
            and not event.state & Gtk.accelerator_get_default_mod_mask()
        ):
            if window.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
                window.unfullscreen()
            else:
                window.fullscreen()
            return True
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
        command,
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
    if (
        title == "SSH Workbench"
        and Path("/opt/stean/.persistent-workstation").is_file()
    ):
        from Xlib import Xatom, display
        from focus_frames import CELL

        connection = display.Display()
        client = connection.create_resource_object(
            "window", window.get_window().get_xid()
        )
        atom = connection.intern_atom(CELL)
        published = None

        def publish(*_):
            nonlocal published
            inset = term.get_style_context().get_padding(Gtk.StateFlags.NORMAL)
            # Include both the actual VTE insets and Xfwm's two pixel edge.
            status = (
                term.get_allocated_height()
                - inset.top
                - (term.get_row_count() - 1) * term.get_char_height()
            )
            sizes = (term.get_char_width(), 2 + inset.left, max(1, status))
            if sizes != published:
                client.change_property(atom, Xatom.CARDINAL, 32, sizes)
                connection.flush()
                published = sizes
            return False

        term.connect_after("size-allocate", publish)
        term.connect_after("char-size-changed", lambda *_: GLib.idle_add(publish))
        GLib.idle_add(publish)
    term.grab_focus()
    Gtk.main()


def main():
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "monitoring"))
    from session_capabilities import prepare_gtk

    prepare_gtk()
    family = (
        "JetBrainsMono Nerd Font Mono"
        if Path(
            "/usr/local/share/fonts/stean/JetBrainsMonoNerdFontMono-Regular.ttf"
        ).exists()
        else "DejaVu Sans Mono"
    )
    run(
        "SSH Workbench",
        ["/usr/bin/tmux", "-u", "attach-session", "-t", "=remote-ssh"],
        lambda w, h, offset: (family, font_points(w, h, offset)),
        (1200, 260),
    )


if __name__ == "__main__":
    main()
