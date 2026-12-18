"""Keep an automatic Xfce viewer off the current workspace until requested."""

import subprocess


class PortableSize:
    """Coalesce handheld and dock events without blocking the GTK input loop."""

    def __init__(self, command, port):
        self.command, self.port = command, port
        self.requested = self.sent = self.inflight = self.child = None
        self.pending = False
        self.retry = 0

    def allocate(self, window, allocation):
        size = allocation.width, allocation.height
        if 640 <= size[0] <= 8192 and 360 <= size[1] <= 8192 and size != self.requested:
            self.requested = size
            self.pending = True

    def sync(self):
        if self.child is not None:
            if self.child.poll() is None:
                return True
            if self.child.returncode == 0:
                self.sent = self.inflight
            else:
                self.retry = 8
            self.child = None
        if self.pending:
            self.pending = False
        elif self.retry:
            self.retry -= 1
        elif self.requested and self.sent != self.requested:
            self.inflight = self.requested
            width, height = self.inflight
            try:
                self.child = subprocess.Popen(
                    self.command(
                        self.port,
                        f"DISPLAY=:0 timeout 8 python3 /opt/stean/modules/desktop/viewer/resize.py {width} {height}",
                        keepalive=True,
                    ),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                )
            except OSError:
                self.retry = 8
        return True


def fullscreen_on_secondary_monitor(window):
    display = window.get_display()
    primary = display.get_primary_monitor() or display.get_monitor_at_point(0, 0)
    for index in range(display.get_n_monitors()):
        if display.get_monitor(index) != primary:
            window.fullscreen_on_monitor(window.get_screen(), index)
            return
    window.fullscreen()


def configure_display(display, shared=False):
    # The controller and the fullscreen desktop may attach simultaneously on
    # the owner-only QEMU socket. Both need a writable, focusable VNC widget.
    display.set_shared_flag(shared)
    display.set_scaling(True)
    display.set_read_only(False)
    display.set_can_focus(True)
    display.set_focus_on_click(True)
    display.set_keyboard_grab(True)
    display.set_force_size(False)



def step_host_workspace(workspace, direction, *, run=subprocess.run):
    """Step from the exact Viewer workspace, never send a key to its guest."""
    if direction not in (-1, 1):
        return False
    command = "/usr/bin/wmctrl"
    try:
        state = run(
            [command, "-d"], check=True, capture_output=True, text=True, timeout=1
        ).stdout
        rows = [line.split(maxsplit=2) for line in state.splitlines()]
        if any(len(row) < 2 or row[1] not in ("*", "-") for row in rows):
            return False
        desktops = [int(row[0]) for row in rows]
        if desktops != list(range(len(rows))):
            return False
        active = [int(row[0]) for row in rows if row[1] == "*"]
        target = workspace + direction
        if active != [workspace] or target not in desktops:
            return False
        run(
            [command, "-s", str(target)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return True


def install_workspace_media_keys(
    display, idle_add, previous_key, next_key, workspace, *, step=step_host_workspace
):
    """Consume exactly Previous/Next, ahead of GtkVnc's default forwarding."""
    directions = {previous_key: -1, next_key: 1}
    pending = False

    def switch(direction):
        nonlocal pending
        try:
            step(workspace, direction)
        finally:
            pending = False
        return False

    def pressed(_, event):
        nonlocal pending
        direction = directions.get(event.keyval)
        if direction is None:
            return False
        if not pending:
            pending = True
            idle_add(switch, direction)
        return True

    def released(_, event):
        return event.keyval in directions

    display.connect("key-press-event", pressed)
    display.connect("key-release-event", released)


def before_mapping(window, workspace):
    # move_to_desktop sends a client message. Xfwm can ignore it for an
    # unmanaged window and then focus a newly mapped fullscreen client. Supply
    # the initial EWMH property before MapRequest and decline focus at map.
    window.set_focus_on_map(False)
    window.set_accept_focus(False)
    window.realize()
    frame = window.get_window()
    frame.set_user_time(0)
    frame.get_display().sync()
    wid = hex(frame.get_xid())
    subprocess.run(
        [
            "xprop",
            "-id",
            wid,
            "-f",
            "_NET_WM_DESKTOP",
            "32c",
            "-set",
            "_NET_WM_DESKTOP",
            str(workspace),
        ],
        check=True,
        timeout=3,
    )
    window.connect_after("map", lambda *_: frame.move_to_desktop(workspace))
    return wid


def accept_input(window, workspace):
    # Keep the VNC display keyboard-accessible once the WM owns the frame.
    frame = window.get_window()
    if not frame:
        return False
    if not window.get_mapped() or frame.get_desktop() != workspace:
        return True
    window.set_accept_focus(True)
    return False
