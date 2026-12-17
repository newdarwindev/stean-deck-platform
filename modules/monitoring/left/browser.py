"""Supervise the native diagnostic and session browsers on this guest desktop."""

import argparse
import fcntl
from html import escape
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from layout import command, display_area, fit

CONFIG = Path.home() / ".config/stean"
BOARD = "https://localhost:8444/boards/Stean-status"


def browser_frames(area):
    x, y, width, height = area
    left, upper, gap = x + 12, y + 12, 16
    width -= 24
    height -= 24
    if width - gap < 320:
        split = (height - gap) * 55 // 100
        return [
            (left, upper, width, split),
            (left, upper + split + gap, width, height - split - gap),
        ]
    split = (width - gap) * 55 // 100
    return [
        (left, upper, split, height),
        (left + split + gap, upper, width - split - gap, height),
    ]


def home_page(urls):
    target = CONFIG / "desktop-home.html"
    links = "".join(
        f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'
        for label, url in (
            ("Diagnostic traces", urls["diagnostics"]),
            ("Sessions", urls["sessions"]),
            ("Open board", BOARD),
        )
    )
    target.write_text(
        '<!doctype html><meta charset="utf-8"><title>Stean Dashboard Home</title>'
        "<style>body{margin:20px;background:#101923;color:#e5eff7;font:16px sans-serif}"
        "nav{display:flex;gap:16px;margin-bottom:12px}a{color:#9ce8e3}"
        "iframe{width:100%;height:80vh;border:0;background:#192734}</style>"
        f'<nav aria-label="Dashboard links">{links}</nav>'
        f'<iframe title="Stean-status board" src="{BOARD}"></iframe>',
        encoding="utf-8",
    )
    return target.as_uri()


def workspace():
    if any(
        line.split()[-1].startswith("rdp")
        for line in command("xrandr", "--listmonitors").splitlines()[1:]
    ):
        return 0
    if len(command("wmctrl", "-d").splitlines()) < 4:
        command("wmctrl", "-n", "4")
    return 3


class Pane:
    def __init__(self, name, url, runtime):
        self.name = name
        self.url = url
        self.cookie = runtime / f"stean-browser-{os.environ['DISPLAY']}-{name}.cookies"
        self.process = None
        self.window = None
        self.retry = 0
        self.refresh = 0

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self.process.stdout.close()
        self.process = self.window = None

    def supervise(self, now):
        if self.process is not None and self.process.poll() is not None:
            self.close()
            self.retry = now + 15
        if self.process is None and now >= self.retry:
            seed = CONFIG / (self.name + ".cookies")
            shutil.copyfile(seed, self.cookie)
            self.process = subprocess.Popen(
                [
                    "surf",
                    "-w",
                    "-T",
                    "-x",
                    "-n",
                    "-B",
                    "-D",
                    "-a",
                    "@",
                    "-z",
                    "0.85",
                    "-c",
                    str(self.cookie),
                    self.url,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            self.refresh = now + 30
        if self.process is not None and self.window is None:
            if select.select([self.process.stdout], [], [], 0)[0]:
                value = self.process.stdout.readline().strip()
                if value.isdecimal():
                    self.window = f"0x{int(value):x}"
        if self.process is not None and now >= self.refresh:
            self.process.send_signal(signal.SIGHUP)
            self.refresh = now + 30


def run(args):
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    display = os.environ["DISPLAY"].replace("/", "_")
    state = runtime / f"stean-browser-{display}.json"
    urls = json.loads((CONFIG / "browser.json").read_text())
    home = home_page(urls)
    target = workspace()
    with state.with_suffix(".lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if args.home:
                state.with_suffix(".home").touch()
            if not args.background:
                command("wmctrl", "-s", str(target))
            return
        panes = [
            Pane("diagnostics", home if args.home else urls["diagnostics"], runtime),
            Pane("sessions", urls["sessions"], runtime),
        ]
        if not args.background:
            command("wmctrl", "-s", str(target))
        placed = {}
        recorded = ()
        try:
            while True:
                now = time.monotonic()
                request = state.with_suffix(".home")
                if request.exists():
                    request.unlink()
                    panes[0].close()
                    panes[0].url = home
                    panes[0].retry = now
                    placed.pop(panes[0].name, None)
                for pane in panes:
                    pane.supervise(now)
                frames = browser_frames(display_area())
                for pane, frame in zip(panes, frames):
                    if pane.window and placed.get(pane.name) != (pane.window, frame):
                        try:
                            command("wmctrl", "-ir", pane.window, "-t", str(target))
                            if fit(pane.window, frame):
                                placed[pane.name] = pane.window, frame
                        except subprocess.SubprocessError:
                            pass
                    elif pane.window is None:
                        placed.pop(pane.name, None)
                windows = tuple(pane.window for pane in panes)
                if windows != recorded:
                    temp = state.with_suffix(".tmp")
                    temp.write_text(json.dumps(windows))
                    temp.replace(state)
                    recorded = windows
                time.sleep(1)
        finally:
            for pane in panes:
                pane.close()
                pane.cookie.unlink(missing_ok=True)
            state.with_suffix(".home").unlink(missing_ok=True)
            state.unlink(missing_ok=True)


def uses_native_browser_manager(persistent, home, environment):
    # Match target-session.sh: the retained guest can have a direct local
    # console and a supervised RDP session at the same time.
    portable_console = str(home / ".config" / "stean-console")
    return persistent and environment.get("XDG_CONFIG_HOME") != portable_console


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", action="store_true")
    parser.add_argument("--background", action="store_true")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    args = parser.parse_args()
    if uses_native_browser_manager(
        Path("/opt/stean/.persistent-workstation").exists(), Path.home(), os.environ
    ):
        from browsers import request

        request("portal" if args.home else "native")
    else:
        run(args)
