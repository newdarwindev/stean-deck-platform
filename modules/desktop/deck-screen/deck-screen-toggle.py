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
# hid-steam Deck state report: R1 (BTN_TR) and Quick Access (BTN_BASE).
BUTTONS = ((8, 0x04), (14, 0x04))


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


def monitor(stream, trigger):
    held = None
    for report in reports(stream):
        chord = all(report[index] & mask for index, mask in BUTTONS)
        if held is None:
            logging.info('Receiving Steam Deck reports. Listening for Quick Access + R1')
        elif chord and not held:
            trigger()
        held = chord


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    if os.geteuid() == 0:
        sys.exit('Run the listener as the desktop user')
    with ThreadPoolExecutor(max_workers=1) as worker:
        monitor(sys.stdin.buffer.raw, lambda: worker.submit(toggle))
