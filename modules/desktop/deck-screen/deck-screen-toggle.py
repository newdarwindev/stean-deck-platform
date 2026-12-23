#!/usr/bin/python3
"""Observe physical Deck reports and dispatch desktop shortcuts without grabbing the pad."""

import json
import logging
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

LOG = logging.getLogger(__name__)
DISPLAY = 'org.gnome.Mutter.DisplayConfig'
PROPERTY = [DISPLAY, '/org/gnome/Mutter/DisplayConfig', DISPLAY, 'PowerSaveMode']
BUS = ['/usr/bin/busctl', '--user', '--timeout=3s']
HEADER = b'report (size 64) (unnumbered) = '
# Valve Deck state packet, as mapped by the kernel's hid-steam driver.
R1 = (8, 0x04)  # BTN_TR
L1 = (8, 0x08)  # BTN_TL
STEAM = (9, 0x20)  # BTN_MODE
QUICK = (14, 0x04)  # BTN_BASE
BUMPER_STEP = {L1[1]: -1, R1[1]: 1}
# Top grips (4) target Strix, bottom grips (5) its incoming RDP desktop.
# Keep the physical report bits independent of the shortcut assignments.
REAR = {
    'L4': (13, 0x02, 'strix', 'screenshot'),
    'L5': (9, 0x80, 'strix-incoming-rdp', 'screenshot'),
    'R4': (13, 0x04, 'strix', 'next-workspace'),
    'R5': (10, 0x01, 'strix-incoming-rdp', 'next-workspace'),
}
# Only the physical gamepad's digital buttons leave the observer. In particular,
# no keyboard, axis, trackpad coordinates, device identifiers or raw HID data.
BUTTONS = {
    'A': (8, 0x80),
    'B': (8, 0x20),
    'X': (8, 0x40),
    'Y': (8, 0x10),
    'UP': (9, 0x01),
    'RIGHT': (9, 0x02),
    'DOWN': (9, 0x08),
    'LEFT': (9, 0x04),
    'VIEW': (9, 0x10),
    'MENU': (9, 0x40),
    'STEAM': STEAM,
    'QUICK': QUICK,
    'L1': L1,
    'R1': R1,
    'L2': (8, 0x02),
    'R2': (8, 0x01),
    'L3': (10, 0x40),
    'R3': (11, 0x04),
    'L_PAD': (10, 0x02),
    'R_PAD': (10, 0x04),
    **{name: binding[:2] for name, binding in REAR.items()},
}
FEED = '/run/stean-deck-live/input.sock'
REAR_SIGNAL = [
    '/dev/newdarwin/SteanDeckControls',
    'dev.newdarwin.SteanDeckControls',
    'RearButton',
    'sss',
]
XDO = '/usr/bin/xdotool'
FOCUS = [
    '/usr/bin/gdbus',
    'call',
    '--session',
    '--timeout',
    '4',
    '--dest',
    'dev.newdarwin.SteanDeckControls',
    '--object-path',
    '/dev/newdarwin/SteanDeckControls',
    '--method',
    'dev.newdarwin.SteanDeckControls.ToggleWorkstation',
]


def power_mode():
    kind, value = subprocess.check_output(BUS + ['get-property', *PROPERTY], text=True).split()
    if kind != 'i' or int(value) not in range(4):
        raise ValueError('Display power control unavailable')
    return int(value)


def toggle():
    try:
        before = power_mode()
        target = 3 if before == 0 else 0
        subprocess.run(BUS + ['set-property', *PROPERTY, 'i', str(target)], check=True)
        LOG.info('Quick Access + R1: display mode %d -> %d', before, power_mode())
    except (OSError, subprocess.SubprocessError, ValueError):
        LOG.exception('Could not switch display power')


def focus_workstation():
    try:
        result = subprocess.check_output(FOCUS, text=True, timeout=6).strip()
        if result == "(true, 'Workstation is hidden; guest remains running')":
            LOG.info('Steam + Quick Access: verified Workstation hidden')
        elif result == "(true, 'Workstation is now in front')":
            LOG.info('Steam + Quick Access: verified Workstation foreground')
        elif result == "(false, 'Repeated Workstation toggle ignored')":
            LOG.info('Steam + Quick Access: repeated toggle ignored')
        else:
            LOG.info('Steam + Quick Access: Workstation toggle not verified')
    except (OSError, subprocess.SubprocessError):
        LOG.info('Steam + Quick Access: native Controls is not reachable on the user session bus')


def capture_rear(key):
    """Retain the local action signal independently of the read-only state feed."""
    _, _, destination, action = REAR[key]
    try:
        subprocess.run(
            BUS + ['emit', *REAR_SIGNAL, key, destination, action], check=True, timeout=2
        )
        LOG.info('Rear button %s: %s / %s', key, destination, action)
    except (OSError, subprocess.SubprocessError):
        LOG.warning('Rear button %s captured, local bus unavailable', key)


def probe_workspace():
    """Ask Mutter where it places a new window before the first workspace change."""
    from Xlib import X, Xatom, Xutil, display

    # The short-lived child inherits only the current login's X credentials.
    # Closing its connection also destroys the probe on timeout or failure.
    with closing(display.Display()) as connection:
        root = connection.screen().root
        atom = connection.intern_atom
        count = root.get_full_property(atom('_NET_NUMBER_OF_DESKTOPS'), Xatom.CARDINAL)
        if not count or len(count.value) != 1:
            raise ValueError('Missing workspace count')
        window = root.create_window(0, 0, 1, 1, 0, X.CopyFromParent)
        window.set_wm_hints(
            flags=Xutil.InputHint | Xutil.StateHint, input=0, initial_state=Xutil.IconicState
        )
        window.change_property(atom('_NET_WM_USER_TIME'), Xatom.CARDINAL, 32, [0])
        window.change_property(
            atom('_NET_WM_STATE'),
            Xatom.ATOM,
            32,
            [atom('_NET_WM_STATE_SKIP_TASKBAR'), atom('_NET_WM_STATE_SKIP_PAGER')],
        )
        desktop = atom('_NET_WM_DESKTOP')
        window.map()
        for _ in range(25):
            assigned = window.get_full_property(desktop, Xatom.CARDINAL)
            if assigned and len(assigned.value) == 1:
                return assigned.value[0], count.value[0]
            time.sleep(0.01)
        raise ValueError('Mutter did not assign a workspace')


def read_desktop(env, *extra):
    """xdotool reports -1 and exits unsuccessfully for a missing current desktop."""
    try:
        return subprocess.check_output(
            [XDO, 'get_desktop', *extra],
            env=env,
            text=True,
            stderr=subprocess.PIPE,
            timeout=2,
        )
    except subprocess.CalledProcessError as error:
        if (error.output or '').strip() != '-1':
            raise
        return None


def workspace_position(env):
    # Fresh GNOME Wayland sessions can have a valid desktop count but no
    # _NET_CURRENT_DESKTOP until the first switch. Never assume desktop 0.
    result = read_desktop(env, 'get_num_desktops')
    if result is None:
        result = subprocess.check_output(
            [sys.executable, '-IB', __file__, '--probe-workspace'],
            env=env,
            text=True,
            timeout=2,
        )
    current, count = map(int, result.split())
    if not 0 <= current < count:
        raise ValueError('Invalid workspace state')
    return current, count


def workspace_label(env, index, count):
    position = f'{index + 1} / {count}'
    try:
        output = subprocess.check_output(
            ['/usr/bin/xprop', '-root', '-notype', '_NET_DESKTOP_NAMES'],
            env={**env, 'LC_ALL': 'C.UTF-8'},
            text=True,
            timeout=0.4,
        )
        names = json.loads('[' + output.partition(' = ')[2] + ']')
        if index < len(names) and isinstance(names[index], str):
            name = ' '.join(names[index].split())[:60]
            if name:
                return f'{position}    {name}'
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return f'Workspace {position}'


def show_workspaces(events, notify, glib):
    """Keep one transient banner, independent of the HID and action threads."""
    notice = None
    while True:
        try:
            try:
                item = events.get(timeout=1.1 if notice else None)
            except queue.Empty:
                notice.close()
                notice = None
                continue
            if item is None:
                return
            title = workspace_label(*item)
            if notice is None:
                notice = notify.Notification.new(title, None, 'view-grid-symbolic')
                for key in ('transient', 'suppress-sound'):
                    notice.set_hint(key, glib.Variant('b', True))
                notice.set_timeout(1100)
            else:
                notice.update(title, None, 'view-grid-symbolic')
            notice.show()
        except glib.Error:
            notice = None


def start_workspace_labels():
    try:
        import gi

        gi.require_version('Notify', '0.7')
        from gi.repository import GLib, Notify
    except (ImportError, ValueError):
        LOG.info('Workspace banners unavailable')
        return None
    Notify.init('Deck workspaces')
    events = queue.SimpleQueue()
    threading.Thread(target=show_workspaces, args=(events, Notify, GLib), daemon=True).start()
    return events.put


def workspace(direction, feedback=None):
    """Ask Mutter for a neighbouring desktop through XWayland, without typing into the focused app."""
    if direction not in (-1, 1):
        raise ValueError('Expected a single workspace step')
    key = 'L1' if direction < 0 else 'R1'
    try:
        locked = subprocess.check_output(
            BUS
            + [
                'call',
                'org.gnome.ScreenSaver',
                '/org/gnome/ScreenSaver',
                'org.gnome.ScreenSaver',
                'GetActive',
            ],
            text=True,
            timeout=2,
        )
        if locked.strip() != 'b false':
            return
        # The system unit has only a user bus, and the display can change on login.
        session = json.loads(
            subprocess.check_output(
                ['/usr/bin/systemctl', '--user', 'show-environment', '-o', 'json'],
                text=True,
                timeout=2,
            )
        )
        env = {name: session[name] for name in ('DISPLAY', 'XAUTHORITY')}
        if not re.fullmatch(r':[0-9]+(?:\.[0-9]+)?', env['DISPLAY']) or not os.path.isabs(
            env['XAUTHORITY']
        ):
            raise ValueError('Expected a local XWayland display')
        current, count = workspace_position(env)
        target = current + direction
        if not 0 <= target < count:
            if feedback:
                feedback((env, current, count))
            return
        subprocess.run([XDO, 'set_desktop', str(target)], env=env, check=True, timeout=2)
        # An EWMH request is asynchronous. Check the result, never retry the tap.
        for _ in range(10):
            observed = read_desktop(env)
            if observed is not None and int(observed) == target:
                LOG.info('%s: Bazzite workspace %d -> %d', key, current + 1, target + 1)
                if feedback:
                    feedback((env, target, count))
                return
            time.sleep(0.02)
        LOG.warning('%s: Bazzite workspace change not confirmed', key)
    except (KeyError, OSError, subprocess.SubprocessError, TypeError, ValueError):
        LOG.warning('%s: Bazzite workspace control unavailable', key)


def reports(stream):
    # debugfs may split a report across reads. Only decode complete Deck frames.
    pending = b''
    while chunk := stream.read(16384):
        lines = (pending + chunk).split(b'\n')
        pending = lines.pop()[-512:]
        for line in lines:
            if not line.startswith(HEADER + b' 01 00 09 40 '):
                continue
            try:
                report = bytes.fromhex(line[len(HEADER) :].decode('ascii'))
            except ValueError:
                continue
            if len(report) == 64:
                yield report
        # Batch the many per-field debug lines following each 4 ms report.
        time.sleep(0.00065)


def bumper_tap(report, pending, trigger):
    """Return None while blocked, zero when armed, or the step awaiting release."""
    # Byte 8 contains the shoulders, face buttons and triggers. Reject any
    # other digital input, including grips, but ignore capacitive touches.
    if (
        report[9]
        or report[10] & 0x47
        or report[11] & 0x04
        or report[13] & 0x06
        or report[QUICK[0]] & QUICK[1]
    ):
        return None
    if not report[8]:
        if pending:
            trigger(pending)
        return 0
    step = BUMPER_STEP.get(report[8])
    return step if pending in (0, step) else None


class ButtonFeed:
    """Best-effort state delivery. Never let an absent or slow UI delay host chords."""

    def __init__(self, sock, path=FEED, clock=time.monotonic):
        self.sock = sock
        self.path = path
        self.clock = clock
        self.previous = None
        self.sample = 0
        self.refresh = 0

    def __call__(self, report):
        now = self.clock()
        bits = (
            report[8],
            report[9],
            report[10] & 0x47,
            report[11] & 4,
            report[13] & 6,
            report[14] & 4,
        )
        if bits == self.previous and now < self.refresh:
            return
        self.previous = bits
        self.refresh = now + 0.5
        self.sample += 1
        held = [key for key, (index, bit) in BUTTONS.items() if report[index] & bit]
        message = json.dumps({'sample': self.sample, 'held': held}).encode('ascii')
        try:
            self.sock.sendto(message, socket.MSG_DONTWAIT, self.path)
        except OSError:
            # A missed sequence makes the next sample a baseline, never a press.
            pass


def monitor(stream, trigger_screen, trigger_focus, trigger_workspace, trigger_rear, publish=None):
    # Require a fresh neutral frame at startup and after any ambiguous triple.
    # Do not grab, suppress or emit input; this parser only observes reports.
    phase = 'wait-neutral'
    screen_was_held = False
    previous = None
    solo = None
    LOG.info(
        'Deck reports: Quick Access + R1 screen, Steam + Quick Access Workstation, '
        'L1/R1 workspaces, L4/L5/R4/R5 capture, digital button feed'
    )
    for report in reports(stream):
        if publish is not None:
            publish(report)
        r1, steam, quick = (bool(report[index] & mask) for index, mask in (R1, STEAM, QUICK))
        if previous is not None:
            for key, (index, mask, _, _) in REAR.items():
                if report[index] & mask and not previous[index] & mask:
                    trigger_rear(key)

        # Wait for release so either order of Quick Access + R1 wins.
        solo = bumper_tap(report, solo, trigger_workspace)
        previous = report
        neutral = not (steam or quick or r1)
        if phase == 'wait-neutral':
            if neutral:
                phase = 'ready'
        elif phase == 'focus':
            if r1:
                phase = 'wait-neutral'
            elif neutral:
                # The viewer must not receive the initiating Steam press as
                # its own screenshot shortcut. Focus only after both release.
                phase = 'ready'
                trigger_focus()
        elif phase == 'screen':
            if steam:
                phase = 'wait-neutral'
            elif neutral:
                phase = 'ready'
                screen_was_held = False
            else:
                if quick and r1 and not screen_was_held:
                    trigger_screen()
                screen_was_held = quick and r1
        elif quick and r1 and steam:
            phase = 'wait-neutral'
        elif quick and steam:
            phase = 'focus'
        elif quick and r1:
            phase = 'screen'
            screen_was_held = True
            trigger_screen()


def toggle_once_per_interval(trigger, clock=time.monotonic):
    """Suppress repeated releases only on the Workstation dispatch lane."""
    last = float('-inf')

    def once():
        nonlocal last
        now = clock()
        elapsed = now - last
        last = now
        if elapsed >= 1.35:
            trigger()

    return once


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    if os.geteuid() == 0:
        sys.exit('Run the listener as the desktop user')
    if sys.argv[1:] == ['--probe-workspace']:
        print(*probe_workspace())
        sys.exit(0)
    labels = start_workspace_labels()
    with (
        ThreadPoolExecutor(max_workers=1) as worker,
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as feed,
    ):
        monitor(
            sys.stdin.buffer.raw,
            lambda: worker.submit(toggle),
            toggle_once_per_interval(lambda: worker.submit(focus_workstation)),
            lambda direction: worker.submit(workspace, direction, labels),
            lambda key: worker.submit(capture_rear, key),
            ButtonFeed(feed),
        )
