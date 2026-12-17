#!/usr/bin/python3
"""Observe Steam Deck controller reports without taking ownership of the pad."""
import logging
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

DISPLAY = 'org.gnome.Mutter.DisplayConfig'
PROPERTY = [DISPLAY, '/org/gnome/Mutter/DisplayConfig', DISPLAY, 'PowerSaveMode']
BUS = ['/usr/bin/busctl', '--user', '--timeout=3s']
HEADER = b'report (size 64) (unnumbered) = '
# Valve Deck state packet, as mapped by the kernel's hid-steam driver.
R1 = (8, 0x04)       # BTN_TR
STEAM = (9, 0x20)    # BTN_MODE
QUICK = (14, 0x04)   # BTN_BASE
FOCUS = ['/usr/bin/gdbus', 'call', '--session', '--timeout', '4',
         '--dest', 'dev.newdarwin.SteanDeckControls',
         '--object-path', '/dev/newdarwin/SteanDeckControls',
         '--method', 'dev.newdarwin.SteanDeckControls.ToggleWorkstation']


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
        logging.info('Quick Access + R1: display mode %d -> %d', before, power_mode())
    except (OSError, subprocess.SubprocessError, ValueError):
        logging.exception('Could not switch display power')


def focus_workstation():
    try:
        result = subprocess.check_output(FOCUS, text=True, timeout=6).strip()
        if result == "(true, 'Workstation is hidden; guest remains running')":
            logging.info('Steam + Quick Access: verified Workstation hidden')
        elif result == "(true, 'Workstation is now in front')":
            logging.info('Steam + Quick Access: verified Workstation foreground')
        elif result == "(false, 'Repeated Workstation toggle ignored')":
            logging.info('Steam + Quick Access: repeated toggle ignored')
        else:
            logging.info('Steam + Quick Access: Workstation toggle not verified')
    except (OSError, subprocess.SubprocessError):
        logging.info('Steam + Quick Access: native Controls is not reachable on the user session bus')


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
                report = bytes.fromhex(line[len(HEADER):].decode('ascii'))
            except ValueError:
                continue
            if len(report) == 64:
                yield report
        # Batch the many per-field debug lines following each 4 ms report.
        time.sleep(0.00065)


def monitor(stream, trigger_screen, trigger_focus):
    # Require a fresh neutral frame at startup and after any ambiguous triple.
    # Do not grab, suppress or emit input; this parser only observes reports.
    phase = 'wait-neutral'
    screen_was_held = False
    logging.info('Deck reports: Quick Access + R1 screen; release Steam + Quick Access for Workstation')
    for report in reports(stream):
        r1, steam, quick = (bool(report[index] & mask) for index, mask in (R1, STEAM, QUICK))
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
    with ThreadPoolExecutor(max_workers=1) as worker:
        monitor(sys.stdin.buffer.raw, lambda: worker.submit(toggle),
                toggle_once_per_interval(lambda: worker.submit(focus_workstation)))
