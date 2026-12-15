"""Keep an automatic Xfce viewer off the current workspace until requested."""

import subprocess


def fullscreen_on_secondary_monitor(window):
    display = window.get_display()
    primary = display.get_primary_monitor() or display.get_monitor_at_point(0, 0)
    for index in range(display.get_n_monitors()):
        if display.get_monitor(index) != primary:
            window.fullscreen_on_monitor(window.get_screen(), index)
            return
    window.fullscreen()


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
