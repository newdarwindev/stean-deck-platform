"""Run the packaged games in an isolated, disposable Xvfb display and PTY."""

import argparse
import fcntl
import os
from pathlib import Path
import pty
import re
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "modules/telemetry/fixtures")
)
import arcade

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop"))
from media import acquire


def fetch_temporary(family, name, groups, base, folder):
    """Exercise the production transfer and receipt path on a disposable display."""
    allowed = acquire.selection(family, name, groups)

    def deliver(_command, stream):
        arcade.receive(stream, folder, allowed)

    acquire.transfer(base, deliver, family, name, groups, folder.name)


def run(program, terminal, out):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 38, 120, 0, 0))
    os.set_blocking(master, False)
    buf = bytearray()

    def read():
        try:
            while len(buf) < 262144:
                chunk = os.read(master, 16384)
                if not chunk:
                    break
                buf.extend(chunk)
        except (BlockingIOError, OSError):
            pass

    def mapped():
        if os.getenv("STEAN_TEST_WM"):
            prop = subprocess.check_output(
                ["xprop", "-root", "_NET_CLIENT_LIST"], text=True
            )
            return bool(re.search(r"# 0x[1-9a-fA-F]", prop))
        windows = subprocess.check_output(["xwininfo", "-root", "-tree"], text=True)
        return any(
            min(int(w), int(h)) > 95
            for w, h in re.findall(r" (\d+)x(\d+)[+-]", windows)
        )

    def frame():
        target = ["-root"]
        if os.getenv("STEAN_TEST_WM"):
            prop = subprocess.check_output(
                ["xprop", "-root", "_NET_CLIENT_LIST"], text=True
            )
            ids = re.findall("0x[0-9a-fA-F]+", prop)
            if not ids:
                return 0
            target = ["-id", ids[-1]]
        raw = subprocess.check_output(["xwd", *target, "-silent"])
        # X11 SDL2 clients can set _NET_WM_NAME to UTF8_STRING without
        # matching xdotool's POSIX window search. Require nonblank pixels.
        count = int(
            subprocess.check_output(
                ["convert", "xwd:-", "-format", "%k", "info:"], input=raw
            )
        )
        if count > 1:
            with out.with_suffix(".png").open("wb") as image:
                subprocess.run(
                    ["convert", "xwd:-", "png:-"], input=raw, stdout=image, check=True
                )
        return count

    proc = subprocess.Popen(
        program,
        pass_fds=arcade.inherited(program),
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    try:
        stop = time.monotonic() + 20
        while proc.poll() is None and time.monotonic() < stop:
            time.sleep(0.12)
            read()
            if terminal and len(buf) > 80:
                break
            if not terminal and mapped():
                time.sleep(1.8 if out.name.startswith("game-") else 0.55)
                if frame() > 1:
                    break
        read()
        ready = proc.poll() is None and (
            len(buf) > 80 if terminal else out.with_suffix(".png").exists()
        )
        if ready and terminal:
            out.with_suffix(".tty").write_bytes(buf)
            os.write(master, b"\x1b[C")
        if not ready or not terminal and buf:
            out.with_suffix(".output").write_bytes(buf)
        return ready, proc.poll(), len(buf)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(1)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
        for fd in arcade.inherited(program):
            os.close(fd)
        os.close(slave)
        os.close(master)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch verified packages into temporary directories on this test host",
    )
    parser.add_argument("names", nargs="*")
    opts = parser.parse_args()
    if not os.environ.get("XAUTHORITY") or "xvfb-run" not in os.environ["XAUTHORITY"]:
        parser.error("Use a fresh xvfb-run display")
    if os.getenv("STEAN_TEST_WM"):
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") or not os.environ.get(
            "STEAN_TEST_SESSION"
        ):
            parser.error("Use a private D-Bus session")
        wm = subprocess.Popen(
            ["xfwm4", "--compositor=off"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(60):
            time.sleep(0.1)
            if not subprocess.run(["wmctrl", "-m"], capture_output=True).returncode:
                break
        if wm.poll() is not None:
            parser.error("Missing isolated Xfwm")
    opts.out.mkdir(mode=0o700, exist_ok=False)
    if opts.fetch:
        arcade.download = fetch_temporary
    failed = []
    with tempfile.TemporaryDirectory(dir=opts.out.parent) as temp:
        for family, entries in arcade.BOOKS.items():
            for name, item in entries.items():
                if opts.names and name not in opts.names:
                    continue
                for i in range(1, 4) if family == "ss" else [1]:
                    label = f"{family}-{name}-{i}"
                    cmd = arcade.command(family, name, i, base=Path(temp))
                    ok, rc, size = run(
                        cmd, item.get("kind") == "Terminal", opts.out / label
                    )
                    if not ok:
                        failed.append(label)
                    print(label, "PASS" if ok else "FAIL", rc, size, flush=True)
    if failed:
        sys.exit(f"Failed: {failed}")


if __name__ == "__main__":
    main()
