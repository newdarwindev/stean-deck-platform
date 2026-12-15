"""Play two independent output streams as children of the Strix workspace."""

import json
import os
import re
import select
import shutil
import struct
import subprocess
import threading
import time

from . import speech, acquire

GUEST = (
    "sudo -n install -d -m 0700 -o operator -g operator /run/stean-media && "
    "exec sudo -nHu operator /usr/bin/python3 -B "
    "/opt/stean/modules/desktop/media/guest_audio.py"
)
ERRORS = (OSError, ValueError, RuntimeError, subprocess.SubprocessError)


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


class Stream:
    def __init__(self, role, cache, reserve, runtime):
        self.role = role
        self.cache = cache
        self.reserve = reserve
        self.marker = runtime / f"stean-{role}-audio.json"
        self.active = threading.Lock()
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
                        updated=int(time.time()),
                    )
                )
                + "\n"
            )
            tmp.replace(self.marker)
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
            subprocess.run(
                player(self.role + "-voice", rate, 1),
                input=audio,
                timeout=50,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            self.voiced += 1
            self.report(link, tag, "played", len(audio) // 2, rate)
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

    def request(self, link, data):
        try:
            ask = json.loads(data)
        except ValueError:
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

    def play(self, link):
        output = None
        self.connections += 1
        try:
            while True:
                if output and not select.select([link.stdout], [], [], 1.5)[0]:
                    close(output)
                    output = None
                    self.status("ready")
                kind, data = frame(link.stdout)
                if kind == b"H":
                    self.status("playing" if output else "ready")
                elif kind == b"T":
                    self.request(link, data)
                elif output or any(data):
                    if not output:
                        output = subprocess.Popen(
                            player(self.role),
                            stdin=subprocess.PIPE,
                            bufsize=0,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                        self.status("playing")
                    if not select.select([], [output.stdin], [], 2)[1]:
                        raise TimeoutError("Unresponsive playback")
                    if output.stdin.write(data) != len(data):
                        raise OSError("Short audio frame")
                    self.frames += len(data) // 4
        finally:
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


def start(runtime, state, profile):
    from guest import ssh_command

    if not shutil.which("pw-play") or not (state / "acceptance.json").is_file():
        return
    for role in ("left", "right"):
        stream = Stream(role, state / "cache", profile["host"]["reserveMiB"], runtime)
        cmd = ssh_command(profile["roles"][role]["ssh"], GUEST, keepalive=True)
        threading.Thread(
            target=stream.follow, args=(cmd,), daemon=True, name=role + "-sound"
        ).start()
