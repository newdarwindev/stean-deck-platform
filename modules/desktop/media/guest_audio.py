"""Output-only audio for the lifetime of one pinned management SSH channel."""

import fcntl
import os
from pathlib import Path
import re
import selectors
import stat
import struct
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "telemetry/fixtures"))
import arcade

RUNTIME = Path("/run/stean-media")
AUDIO = 48000 * 2 * 2


def sink(roots, run, output):
    libs = [d / "usr/lib/x86_64-linux-gnu" for d in roots]
    (modules,) = (roots[-1] / "usr/lib").glob("pulse-*/modules")
    libpath = [modules, *(path for lib in libs for path in (lib, lib / "pulseaudio"))]
    binaries = roots[-1] / "usr/bin"
    env = {
        "HOME": str(Path.home()),
        "PATH": "/usr/bin:/bin",
        "LD_LIBRARY_PATH": ":".join(map(str, libpath)),
        "XDG_RUNTIME_DIR": str(run),
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=" + str(run / "bus"),
        "PULSE_SERVER": "unix:" + str(run / "pulse/native"),
        "LANG": "C.UTF-8",
    }
    # Ignore the system configuration. No discovery, hardware or TCP modules.
    args = [
        binaries / "pulseaudio",
        "-n",
        "--daemonize=no",
        "--disable-shm=true",
        "--exit-idle-time=-1",
        "--high-priority=no",
        "--realtime=no",
        "--use-pid-file=no",
        "--fail=true",
        "--disallow-module-loading",
        "-p",
        modules,
        "--load=module-native-protocol-unix",
        f"--load=module-pipe-sink sink_name=stean file={output} format=s16le rate=48000 channels=2",
        "--load=module-suspend-on-idle timeout=1",
    ]
    return args, env


def packet(kind, payload=b""):
    sys.stdout.buffer.write(struct.pack(">cI", kind, len(payload)) + payload)
    sys.stdout.buffer.flush()


def reply(data, folder):
    # Only tightly constrained numeric receipts cross back into the guest.
    if not re.fullmatch(
        rb"[a-f0-9]{32} (?:played|busy|failed) [0-9]{1,7} [0-9]{1,5}", data
    ):
        return
    tmp = folder / "result.new"
    tmp.unlink(missing_ok=True)
    with tmp.open("xb") as f:
        f.write(data)
    tmp.replace(folder / "result")


def tune_output(fd):
    # A 64 KiB pipe reports 341 ms of sink latency to GStreamer. WebKit
    # drops short cues as late before they ever reach pw-play. One frame
    # packet provides 21.3 ms at stereo 48 kHz without changing volume.
    return fcntl.fcntl(fd, fcntl.F_SETPIPE_SZ, 4096)


def stream(proc, output, folder):
    cmd = folder / "requests"
    if not cmd.is_fifo():
        os.mkfifo(cmd, 0o600)
    for file in (cmd, output):
        if not stat.S_ISFIFO(file.lstat().st_mode) or file.stat().st_uid != os.getuid():
            raise ValueError("Invalid playback path")
    control = os.open(cmd, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    sound = os.open(output, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        tune_output(sound)
        with selectors.DefaultSelector() as watch:
            for fd in (0, control, sound):
                watch.register(fd, selectors.EVENT_READ)
            last = due = time.monotonic()
            packet(b"H")
            buffer = b""
            tail = b""
            while proc.poll() is None:
                for key, _ in watch.select(4):
                    data = os.read(key.fd, 4096)
                    if not data:
                        return
                    if key.fd == 0:
                        buffer += data
                        while b"\n" in buffer:
                            line, buffer = buffer.split(b"\n", 1)
                            reply(line, folder)
                        if len(buffer) > 128:
                            return
                    elif key.fd == control:
                        for item in data.splitlines():
                            if 1 <= len(item) <= 2048:
                                packet(b"T", item)
                    else:
                        # module-pipe-sink is driven by the FIFO consumer.
                        # Bound the lead and keep stereo frames intact.
                        data = tail + data
                        n = len(data) // 4 * 4
                        tail = data[n:]
                        if n:
                            packet(b"A", data[:n])
                            now = time.monotonic()
                            due = max(now - 0.035, due) + n / AUDIO
                            if due > now:
                                time.sleep(due - now)
                if time.monotonic() - last >= 15:
                    packet(b"H")
                    last = time.monotonic()
    finally:
        os.close(control)
        os.close(sound)


def serve(folder=RUNTIME, run=None, cache=arcade.CACHE, base=arcade.DATA):
    os.umask(0o077)
    run = run or Path(f"/run/user/{os.getuid()}")
    if (
        folder.is_symlink()
        or folder.stat().st_uid != os.getuid()
        or folder.stat().st_mode & 0o077
    ):
        raise RuntimeError("Private runtime required")
    with (folder / "active.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        roots, _ = arcade.install("sound", "playback", cache, base)
        output = folder / "pcm"
        native = run / "pulse/native"
        # Preserve a pre-existing sound stack. Only recover our own stale socket.
        marker = folder / "socket-owner"
        if native.exists():
            if (
                native.is_symlink()
                or not native.is_socket()
                or not marker.exists()
                or marker.read_text() != str(native.stat().st_ino)
            ):
                raise RuntimeError("A different audio session owns playback")
            native.unlink()
        if output.is_fifo():
            output.unlink()
        cmd, env = sink(roots, run, output)
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(80):
                if proc.poll() is not None:
                    break
                if output.is_fifo() and native.is_socket():
                    marker.write_text(str(native.stat().st_ino))
                    stream(proc, output, folder)
                    return
                time.sleep(0.05)
            raise RuntimeError("No output device")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    try:
        serve()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        sys.exit(1)
