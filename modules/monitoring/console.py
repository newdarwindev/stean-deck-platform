"""Run the native monitoring panels on the local Xfce seat."""

import argparse
import os
from pathlib import Path
import signal
import subprocess
import time

from layout import display_area

BASE = Path(__file__).resolve().parent
SETTINGS = Path.home() / ".config/stean"
MODE = SETTINGS / "console-mode"
MODES = ("auto", "compact", "expanded")


def current_area():
    """Return None while a busy graphical seat temporarily misses its query."""
    try:
        return display_area()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def panels(role, width, height):
    if role == "right":
        configs = [(BASE / "right/console.conf", min(480, width - 24), "Stean Resources")]
        if width >= 1280:
            configs.append(
                (
                    BASE / "right/repositories.conf",
                    min(1375, width - 540),
                    "Stean Repositories",
                )
            )
        return configs
    try:
        selected = MODE.read_text().strip()
    except FileNotFoundError:
        selected = "auto"
    if selected not in MODES[1:]:
        selected = "compact" if width < 1280 or height < 1000 else "expanded"
    panel_width = 340 if selected == "compact" else 480
    return [
        (
            BASE / "left/console.conf",
            min(panel_width, width - 24),
            f"Stean Console · {selected}",
        )
    ]


def run(role):
    children = []
    current = None
    browser = None
    browser_retry = 0

    def stop(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            area = current_area()
            if area is None:
                time.sleep(3)
                continue
            wanted = panels(role, *area[2:])
            state = area, wanted
            if state != current or any(child.poll() is not None for child in children):
                for child in children:
                    if child.poll() is None:
                        child.terminate()
                    child.wait()
                children.clear()
                for config, size, title in wanted:
                    children.append(
                        subprocess.Popen(
                            ["conky", "-c", str(config)],
                            env={
                                **os.environ,
                                "STEAN_PANEL_WIDTH": str(size),
                                "STEAN_PANEL_TITLE": title,
                            },
                        )
                    )
                current = state
            now = time.monotonic()
            if (
                role == "left"
                and now >= browser_retry
                and (browser is None or browser.poll() is not None)
                and (SETTINGS / "browser.json").exists()
            ):
                browser = subprocess.Popen(
                    ["python3", str(BASE / "left/browser.py"), "--background"]
                )
                browser_retry = now + 15
            time.sleep(3)
    finally:
        if browser is not None:
            children.append(browser)
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("left", "right"))
    parser.add_argument("--mode", choices=MODES)
    args = parser.parse_args()
    if args.mode:
        if args.role != "left":
            parser.error("only the left console has selectable modes")
        SETTINGS.mkdir(parents=True, exist_ok=True)
        temporary = MODE.with_name(f"{MODE.name}.{os.getpid()}")
        temporary.write_text(args.mode + "\n")
        temporary.replace(MODE)
    else:
        run(args.role)


if __name__ == "__main__":
    main()
