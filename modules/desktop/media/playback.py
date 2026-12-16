"""Mix two guest playback devices through the Viewer, then play on Strix."""

from array import array

import json
import os
import re
from secrets import randbelow
import shlex
import select
import shutil
import struct
import subprocess
import threading
import time

from . import speech, acquire
import mock_sites

GUEST = (
    "sudo -n install -d -m 0700 -o operator -g operator /run/stean-media && "
    "exec sudo -nHu operator /usr/bin/python3 -B "
    "/opt/stean/modules/desktop/media/guest_audio.py"
)
ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)


SCRIPT = "/opt/stean/modules/desktop/media/guest_audio.py"
MASTER = (
    "sudo -n install -d -m 0700 -o deck -g deck /run/stean-media && "
    "exec /usr/bin/python3 -B " + SCRIPT
)


def link_player(ssh, profile, role, source, rate=48000, channels=2):
    if (
        role == "viewer"
        and source in ("left", "right")
        and (rate, channels) == (48000, 2)
    ):
        prefix = ["exec"]
    elif role in ("left", "right") and source in ("music", "speech"):
        prefix = ["exec", "sudo", "-nHu", "operator"]
    else:
        raise ValueError("No playback route")
    cmd = shlex.join(
        [
            *prefix,
            "/usr/bin/python3",
            "-B",
            SCRIPT,
            "--player",
            source,
            str(rate),
            str(channels),
        ]
    )
    return ssh(profile["roles"][role]["ssh"], cmd, keepalive=True)


def player(role, rate=48000, channels=2):
    return [
        "pw-play",
        "--raw",
        "--format=s16",
        f"--channels={channels}",
        f"--rate={rate}",
        "--latency=40ms",
        "--volume=0.34",
        "--properties",
        f'{{ media.name = "Stean Deck {role}" node.name = "stean-{role}" }}',
        "-",
    ]


def receive(pipe, n):
    data = bytearray()
    while len(data) < n:
        if not select.select([pipe], [], [], 40)[0]:
            raise TimeoutError("Playback channel idle")
        part = os.read(pipe.fileno(), n - len(data))
        if not part:
            raise EOFError
        data.extend(part)
    return bytes(data)


def frame(pipe):
    kind, n = struct.unpack(">cI", receive(pipe, 5))
    if (
        (kind == b"A" and 0 < n <= 4096 and n % 4 == 0)
        or (kind == b"T" and 0 < n <= 2048)
        or (kind == b"H" and n == 0)
    ):
        return kind, receive(pipe, n)
    raise ValueError("Unexpected playback frame")


def close(proc):
    if not proc:
        return
    try:
        proc.stdin.close()
    except OSError:
        pass
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def pages_command(ssh_command, guest_port, site, tag, port):
    if not mock_sites.valid(site, tag) or not 40200 <= port <= 59800:
        raise ValueError("Unregistered site or port")
    remote = shlex.join(
        [
            "exec",
            "sudo",
            "-nHu",
            "operator",
            "python3",
            "-B",
            "/opt/stean/modules/telemetry/mock_sites.py",
            "--visit",
            site,
            tag,
            str(port),
        ]
    )
    argv = ssh_command(guest_port, remote)
    argv[1:1] = [
        "-R",
        f"127.0.0.1:{port}:{mock_sites.HOST}:443",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=10",
        "-o",
        "ServerAliveCountMax=2",
    ]
    return argv


class Stream:
    def __init__(self, role, cache, reserve, runtime, profile=None, master=None):
        self.profile = profile
        self.master = master
        self.previews = None
        self.peak = 0
        self.signal = 0
        self.packets = 0
        self.online = False
        self.role = role
        self.cache = cache
        self.reserve = reserve
        self.marker = runtime / f"stean-{role}-audio.json"
        self.active = threading.Lock()
        self.pages = threading.Lock()
        self.transfers = threading.BoundedSemaphore(2)
        self.frames = 0
        self.voiced = 0
        self.connections = 0

    def status(self, state):
        try:
            tmp = self.marker.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    dict(
                        state=state,
                        connections=self.connections,
                        frames=self.frames,
                        spoken=self.voiced,
                        packets=self.packets,
                        signalPackets=self.signal,
                        peak=self.peak,
                        updated=int(time.time()),
                    )
                )
                + "\n"
            )
            tmp.replace(self.marker)
            self.peak = 0
        except OSError:
            pass

    @staticmethod
    def report(link, tag, state, samples=0, rate=0):
        try:
            link.stdin.write(f"{tag} {state} {samples} {rate}\n".encode())
        except (OSError, ValueError):
            pass

    def pronounce(self, link, tag, voice, text):
        try:
            rate, audio = speech.synthesize(self.cache, self.reserve, voice, text)
            if link.poll() is not None:
                return
            from guest import ssh_command

            if not self.master or not self.master.online:
                raise OSError("Viewer playback offline")
            channels = 2 if rate == 48000 else 1
            kind = "music" if channels == 2 else "speech"
            first = self.signal, self.master.signal
            subprocess.run(
                link_player(ssh_command, self.profile, self.role, kind, rate, channels),
                input=audio,
                timeout=50,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            for _ in range(22):
                if (
                    self.signal > first[0]
                    and self.master.signal > first[1]
                    and self.master.online
                ):
                    self.voiced += 1
                    self.report(link, tag, "played", len(audio) // (2 * channels), rate)
                    break
                time.sleep(0.1)
            else:
                self.report(link, tag, "silent")
        except BlockingIOError:
            self.report(link, tag, "busy")
        except ERRORS:
            self.report(link, tag, "failed")
        finally:
            self.active.release()

    def download(self, ask):
        try:
            acquire.request(self.cache, self.role, ask)
        except (*ERRORS, KeyError, TypeError):
            pass
        finally:
            self.transfers.release()

    def visit(self, site, tag):
        from guest import ssh_command, PROFILE

        try:
            guest_port = PROFILE["roles"][self.role]["ssh"]
            cmd = pages_command(
                ssh_command, guest_port, site, tag, 40200 + randbelow(19601)
            )
            # The SSH channel lasts exactly as long as the guest's WebKit window.
            # Keep stdin open as a liveness signal even with no keyboard input.
            with subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as transport:
                transport.wait()
        except ERRORS:
            pass
        finally:
            self.pages.release()

    def request(self, link, data):
        if self.role == "viewer":
            return
        try:
            ask = json.loads(data)
        except ValueError:
            return
        if isinstance(ask, dict) and set(ask) == {"preview", "tag"}:
            if self.previews:
                self.previews.submit(self.role, ask["preview"], ask["tag"])
            return
        if isinstance(ask, dict) and set(ask) == {"site", "tag"}:
            if mock_sites.valid(ask["site"], ask["tag"]) and self.pages.acquire(
                blocking=False
            ):
                threading.Thread(
                    target=self.visit, args=(ask["site"], ask["tag"]), daemon=True
                ).start()
            return
        if isinstance(ask, dict) and set(ask) == {"ticket", "name", "groups", "family"}:
            if self.transfers.acquire(blocking=False):
                threading.Thread(target=self.download, args=(ask,), daemon=True).start()
            return
        if not isinstance(ask, dict) or set(ask) != {"tag", "voice", "text"}:
            return
        tag, voice, text = ask["tag"], ask["voice"], ask["text"]
        if (
            not isinstance(tag, str)
            or not re.fullmatch(r"[a-f0-9]{32}", tag)
            or not speech.valid(voice, text)
        ):
            return
        if not self.active.acquire(blocking=False):
            self.report(link, tag, "busy")
            return
        threading.Thread(
            target=self.pronounce, args=(link, tag, voice, text), daemon=True
        ).start()

    def destination(self):
        if self.role == "viewer":
            return player("viewer")
        from guest import ssh_command

        return link_player(ssh_command, self.profile, "viewer", self.role)

    def play(self, link):
        output = None
        self.connections += 1
        written = last_signal = 0
        try:
            while True:
                if output and not select.select([link.stdout], [], [], 1.5)[0]:
                    close(output)
                    output = None
                    self.status("ready")
                kind, data = frame(link.stdout)
                self.online = True
                if kind == b"H":
                    self.status("playing" if output else "ready")
                elif kind == b"T":
                    self.request(link, data)
                else:
                    self.packets += 1
                    now = time.monotonic()
                    signal = any(data)
                    if signal:
                        last_signal = now
                    elif output and now - last_signal > 1.5:
                        close(output)
                        output = None
                    if signal or output:
                        if not output:
                            output = subprocess.Popen(
                                self.destination(),
                                stdin=subprocess.PIPE,
                                bufsize=0,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                        if not select.select([], [output.stdin], [], 2)[1]:
                            raise TimeoutError("Unresponsive playback")
                        if output.stdin.write(data) != len(data):
                            raise OSError("Short audio frame")
                        self.frames += len(data) // 4
                        if signal:
                            samples = array("h", data)
                            self.peak = max(self.peak, max(samples), -min(samples))
                            self.signal += 1
                    if now - written >= 0.5:
                        self.status("playing" if output else "ready")
                        written = now
        finally:
            self.online = False
            close(output)

    def follow(self, command):
        while True:
            link = None
            try:
                link = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    bufsize=0,
                )
                self.play(link)
            except (EOFError, *ERRORS):
                pass
            finally:
                close(link)
                self.status("disconnected")
            time.sleep(5)


def start(runtime, state, profile, previews=None):
    from guest import ssh_command

    if not shutil.which("pw-play") or not (state / "acceptance.json").is_file():
        return
    master = None
    for role in ("viewer", "left", "right"):
        stream = Stream(
            role,
            state / "cache",
            profile.get("host", {}).get("reserveMiB", 3072),
            runtime,
            profile,
            master,
        )
        stream.previews = previews
        if role == "viewer":
            master = stream
        cmd = ssh_command(
            profile["roles"][role]["ssh"],
            MASTER if role == "viewer" else GUEST,
            keepalive=True,
        )
        threading.Thread(
            target=stream.follow, args=(cmd,), daemon=True, name=role + "-sound"
        ).start()
