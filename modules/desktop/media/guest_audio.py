"""Output-only audio for the lifetime of one pinned management SSH channel."""

import fcntl
import os
from pathlib import Path
import re
import selectors
import stat
import socket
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
        "--load=module-device-restore restore_volume=true restore_muted=true",
        f"--load=module-pipe-sink sink_name=stean file={output} format=s16le rate=48000 channels=2 sink_properties=device.description=Stean-{socket.gethostname().split('.')[0].title()}",
        "--load=module-suspend-on-idle timeout=1",
    ]
    return args, env


def packet(kind, payload=b""):
    sys.stdout.buffer.write(struct.pack(">cI", kind, len(payload)) + payload)
    sys.stdout.buffer.flush()


def reply(data, folder):
    # Only tightly constrained numeric receipts cross back into the guest.
    if not re.fullmatch(
        rb"[a-f0-9]{32} (?:played|busy|failed|silent) [0-9]{1,7} [0-9]{1,5}", data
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


RUN = Path(f"/run/user/{os.getuid()}")
NATIVE = RUN / "pulse/native"
OUTPUT = RUNTIME / "pcm"
MARKER = RUNTIME / "socket-owner"
MASTER = Path("/opt/stean/packaged/mixer")


def roots():
    if socket.gethostname().split(".")[0] == "viewer":
        return [MASTER]
    return arcade.install("sound", "playback")[0]


def validate():
    os.umask(0o077)
    for folder in (RUNTIME, RUN):
        meta = folder.lstat()
        if (
            not stat.S_ISDIR(meta.st_mode)
            or meta.st_uid != os.getuid()
            or meta.st_mode & 0o077
        ):
            raise RuntimeError("Private runtime required")


def owned():
    return (
        not NATIVE.is_symlink()
        and NATIVE.is_socket()
        and NATIVE.stat().st_uid == os.getuid()
        and MARKER.is_file()
        and MARKER.read_text() == str(NATIVE.stat().st_ino)
    )


def locked(name):
    with (RUNTIME / name).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


def run_sink():
    # Keep applications attached across short transport outages, including
    # a workspace update. The output process expires after the last consumer.
    with (RUNTIME / "mixer.lock").open("a") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if NATIVE.exists() or NATIVE.is_symlink():
            if not owned():
                raise RuntimeError("A different audio session owns playback")
            NATIVE.unlink()
        if OUTPUT.is_fifo():
            OUTPUT.unlink()
        MARKER.unlink(missing_ok=True)
        cmd, env = sink(roots(), RUN, OUTPUT)
        proc = subprocess.Popen(
            cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL
        )
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("Audio mixer exited")
                if OUTPUT.is_fifo() and NATIVE.is_socket():
                    MARKER.write_text(str(NATIVE.stat().st_ino))
                    break
                time.sleep(0.04)
            else:
                raise RuntimeError("No output device")
            idle = time.monotonic()
            while proc.poll() is None:
                if locked("active.lock"):
                    idle = time.monotonic()
                elif time.monotonic() - idle > 25:
                    break
                time.sleep(1)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


class Mixer:
    def __init__(self):
        self.checked = 0

    def poll(self):
        now = time.monotonic()
        if now - self.checked >= 1:
            if not locked("mixer.lock") or not owned():
                return 1
            self.checked = now
        return None


def serve():
    with (RUNTIME / "active.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not locked("mixer.lock"):
            subprocess.Popen(
                [sys.executable, "-B", __file__, "--sink"],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        for _ in range(140):
            if locked("mixer.lock") and owned() and OUTPUT.is_fifo():
                stream(Mixer(), OUTPUT, RUNTIME)
                return
            time.sleep(0.05)
        raise RuntimeError("Playback did not start")


def playback_command(binaries, label, rate, channels):
    if label not in ("left", "right", "speech", "music") or (rate, channels) not in (
        (16000, 1),
        (22050, 1),
        (24000, 1),
        (48000, 2),
    ):
        raise ValueError("Unknown audio source")
    return [
        binaries / "pacat",
        "--playback",
        "--raw",
        "--device=stean",
        "--format=s16le",
        f"--rate={rate}",
        f"--channels={channels}",
        "--latency-msec=75",
        "--process-time-msec=15",
        "--client-name=Stean Deck",
        "--stream-name=Stean " + label.title(),
    ]


def player(args):
    if not owned() or not locked("mixer.lock"):
        raise RuntimeError("No managed output")
    paths = roots()
    _, env = sink(paths, RUN, OUTPUT)
    bins = paths[-1] / "usr/bin"
    if args == ["--level"]:
        command = [bins / "pactl", "-f", "json", "list", "sinks"]
    else:
        _, label, rate, channels = args
        command = playback_command(bins, label, int(rate), int(channels))
    os.execve(command[0], command, env)


if __name__ == "__main__":
    try:
        validate()
        args = sys.argv[1:]
        if not args:
            serve()
        elif args == ["--sink"]:
            run_sink()
        elif args[0] == "--player" or args == ["--level"]:
            player(args)
        else:
            sys.exit(2)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        sys.exit(1)
