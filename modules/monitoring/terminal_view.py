"""Width-aware, low-redraw terminal presentation shared by the guest observers."""

import os
import re
import shutil
import sys
import subprocess
import time
import unicodedata

CYAN = "81;203;255"
INK = "229;237;245"
MUTED = "166;184;202"
GREEN = "134;223;201"
AMBER = "255;208;152"
RED = "255;130;147"
PURPLE = "206;178;255"


def fit(value, cells):
    text = re.sub(r"[\t\r\n]+", " ", str(value).replace("\x1b", "")).rstrip()
    out = ""
    n = 0
    for c in text:
        if unicodedata.category(c)[0] == "C":
            continue
        step = (
            0
            if unicodedata.combining(c)
            else 2
            if unicodedata.east_asian_width(c) in "WF"
            else 1
        )
        if n + step > cells:
            return out[:-1] + "…" if out else ""
        out += c
        n += step
    return out


def tone(value, warning=80, critical=95):
    if value is None:
        return MUTED
    return RED if value >= critical else AMBER if value >= warning else GREEN


class Screen:
    def __init__(self, width, height):
        self.width = max(1, width - 3)
        self.height = height
        self.rows = []

    def line(self, text="", color=INK, bold=False):
        value = fit(text, self.width)
        weight = "1;" if bold else ""
        self.rows.append(f" \033[{weight}38;2;{color}m{value}\033[0m" if value else "")

    def pair(self, left, right, color=INK):
        end = fit(right, self.width // 2)
        caption = fit(left, self.width - len(end) - 1)
        spaces = " " * max(1, self.width - len(caption) - len(end))
        self.rows.append(
            f" \033[38;2;{MUTED}m{caption}\033[0m{spaces}\033[38;2;{color}m{end}\033[0m"
        )

    def section(self, title):
        self.line(title, CYAN, True)


def watch(collect, draw, interval=5):
    last = []
    frame = None
    failed = False
    updated = 0
    deadline = 0
    size = None
    sys.stdout.write("\033[?25l\033[2J")
    try:
        while True:
            now = time.monotonic()
            refresh = now >= deadline
            if refresh:
                try:
                    frame = collect()
                    failed = False
                    updated = time.monotonic()
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    IndexError,
                    subprocess.SubprocessError,
                ):
                    failed = True
                deadline = max(now + interval, time.monotonic() + 1)
            current = shutil.get_terminal_size()
            if refresh or current != size:
                view = Screen(*current)
                if current != size:
                    last = []
                    size = current
                    sys.stdout.write("\033[2J")
                if not updated:
                    view.line(
                        "Unavailable  ·  retrying"
                        if failed
                        else "Waiting for the first sample",
                        AMBER,
                    )
                else:
                    draw(view, frame)
                    if failed or now - updated > interval * 2:
                        view.rows[:1] = [" \033[33mSTALE   ·   retrying\033[0m"]
                rows = (view.rows + [""] * current.lines)[: current.lines]
                for n, row in enumerate(rows):
                    if len(last) <= n or last[n] != row:
                        sys.stdout.write(f"\033[{n + 1};1H{row}\033[K")
                last = rows
                sys.stdout.flush()
            time.sleep(0.4)
    finally:
        os.write(1, b"\033[0m\033[?25h")
