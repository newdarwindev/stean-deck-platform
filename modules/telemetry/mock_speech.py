"""Forward one plain-text speech request through the active workstation channel."""

import json
import os
from pathlib import Path
import re
import stat
import time
import uuid

from mock_sources import entries

FOLDER = Path("/run/stean-media")
HELP = "Try `.tts english Hello from Stean Deck`, `.tts music Warm jazz` or `.tts list`. Use one line of up to 240 printable characters. Your prompt stays in your usual Codex history."
UNAVAILABLE = "Host playback is unavailable. Check the Strix workstation connection and audio output."


def parse(prompt):
    match = re.fullmatch(r"\.tts[ \t]+([a-z0-9-]+)[ \t]+(.+)", prompt, re.I | re.ASCII)
    if not match:
        return None
    name, text = match[1].lower(), match[2].strip()
    if name not in entries("tts"):
        from difflib import get_close_matches

        suggestions = (
            get_close_matches(name, entries("tts"), n=2, cutoff=0.48)
            if len(name) <= 32
            else []
        )
        hint = (
            " Try "
            + " or ".join(f"`.tts {voice} Hello`" for voice in suggestions)
            + "."
            if suggestions
            else ""
        )
        return {
            "id": "tts-help",
            "reply": f"Unknown voice or music model.{hint} Use `.tts list` for all choices.",
        }
    if not 0 < len(text) <= 240 or not text.isprintable():
        return {"id": "tts-help", "reply": HELP}
    return {"id": "tts-" + name, "speech": (name, text)}


def send(folder, message):
    """Send exactly one short, atomic message through the private guest channel."""
    try:
        meta = folder.lstat()
        if (
            not stat.S_ISDIR(meta.st_mode)
            or meta.st_uid != os.getuid()
            or meta.st_mode & 0o077
        ):
            return False
        fifo = folder / "requests"
        if not stat.S_ISFIFO(fifo.lstat().st_mode):
            return False
        fd = os.open(fifo, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            mode = os.fstat(fd)
            if (
                not stat.S_ISFIFO(mode.st_mode)
                or mode.st_uid != os.getuid()
                or mode.st_mode & 0o077
            ):
                return False
            if len(message) > os.fpathconf(fd, "PC_PIPE_BUF") or os.write(
                fd, message
            ) != len(message):
                return False
        finally:
            os.close(fd)
        return True
    except (OSError, ValueError):
        return False


def request(name, text, folder=FOLDER, seconds=95):
    if (
        name not in entries("tts")
        or not 0 < len(text) <= 240
        or not text.strip()
        or not text.isprintable()
    ):
        return HELP
    tag = uuid.uuid4().hex
    message = (
        json.dumps(dict(tag=tag, voice=name, text=text), ensure_ascii=False).encode()
        + b"\n"
    )
    try:
        if not send(folder, message):
            return UNAVAILABLE
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            time.sleep(0.14)
            result = folder / "result"
            try:
                if (
                    not result.is_file()
                    or result.is_symlink()
                    or result.stat().st_size > 96
                ):
                    continue
                raw = result.read_text(encoding="ascii")
            except FileNotFoundError:
                continue
            reply = re.fullmatch(
                rf"{tag} (played|busy|failed|silent) ([0-9]{{1,7}}) ([0-9]{{1,5}})", raw
            )
            if not reply:
                continue
            if reply[1] == "silent":
                return "No audio reached Strix. Check mute and volume on this guest and the Viewer."
            if reply[1] == "busy":
                return "The host is busy. Try a CPU voice such as `.tts english Hello` or wait for the current playback."
            frames, rate = int(reply[2]), int(reply[3])
            if (
                reply[1] == "played"
                and rate in (16000, 22050, 24000, 48000)
                and 0 < frames <= 45 * rate
            ):
                return f"**{entries('tts')[name]['title']}**  \nPlayed on Strix · {frames / rate:.2f} s · {rate:,} Hz"
            return UNAVAILABLE
    except (OSError, ValueError):
        return UNAVAILABLE
    return "No playback receipt from Strix. Check the workstation before retrying."
