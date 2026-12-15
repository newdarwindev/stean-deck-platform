"""Fetch exactly one requested set of pinned files. Retain no archive after delivery."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import sys
import shlex
import tarfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules/telemetry"))
from fixtures import arcade

LOCK = ROOT / "modules/telemetry/fixtures/arcade-lock.json"
TOOL = "/opt/stean/modules/telemetry/fixtures/arcade.py"
PREFIX = ["exec", "sudo", "-nHu", "operator", "python3", "-B", TOOL]


def sources(lock):
    result = {}
    for package in lock["packages"].values():
        path = package["file"]
        if (
            not path.startswith("pool/main/")
            or ".." in path
            or not path.endswith(".deb")
        ):
            raise ValueError("Requires Debian main")
        result[package["sha256"]] = "https://deb.debian.org/debian/" + path
    for rom in lock["roms"].values():
        if not re.fullmatch(r"[a-f0-9]{40}", rom["commit"]):
            raise ValueError("A ROM must be pinned to a source revision")
        prefix = (
            f"https://raw.githubusercontent.com/{rom['repository']}/{rom['commit']}/"
        )
        result[rom["sha256"]] = prefix + rom["path"]
        result[rom["licenseSHA256"]] = prefix + "LICENSE"
    if any(not re.fullmatch(r"[a-f0-9]{64}", key) for key in result):
        raise ValueError("Missing content digest")
    return result


def cache_file(folder, key, url):
    path = folder / key
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            partial = Path(temp) / "download"
            subprocess.run(
                [
                    "curl",
                    "-fLsS",
                    "--proto",
                    "=https",
                    "--max-time",
                    "90",
                    "--retry",
                    "2",
                    "--max-filesize",
                    "100663296",
                    "-o",
                    str(partial),
                    url,
                ],
                check=True,
            )
            if hashlib.sha256(partial.read_bytes()).hexdigest() != key:
                raise ValueError("Invalid archive from " + url)
            partial.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != key:
        raise ValueError("Incorrect cached asset " + key)
    return path


def selection(family, name, groups):
    if (
        not isinstance(groups, list)
        or not groups
        or not all(isinstance(i, str) for i in groups)
    ):
        raise ValueError("Missing download group")
    choices = arcade.groups(family, name)
    if len(groups) > len(choices) or not set(groups) <= choices.keys():
        raise ValueError("Not a registered package group")
    return {key for group in groups for key in choices[group]}


def transfer(folder, send, family, name, groups, ticket):
    urls = sources(arcade.LOCK)
    keys = sorted(selection(family, name, groups))
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        directory = Path(tmp)
        with ThreadPoolExecutor(3) as pool:
            files = list(pool.map(lambda k: cache_file(directory, k, urls[k]), keys))
        with tempfile.TemporaryFile(dir=directory) as stream:
            with tarfile.open(mode="w", fileobj=stream) as archive:
                for file in files:
                    archive.add(file, file.name, recursive=False)
            stream.seek(0)
            send(shlex.join([*PREFIX, "receive", family, name, ticket]), stream)


def audio(cache, remote):
    for role in ("left", "right"):
        output = remote(role, shlex.join(PREFIX + ["missing", "sound", "playback"]))
        groups = json.loads(output)
        if groups:
            transfer(
                cache,
                lambda c, s: remote(role, c, stream=s),
                "sound",
                "playback",
                groups,
                "audio",
            )
        if json.loads(
            remote(role, shlex.join(PREFIX + ["missing", "sound", "playback"]))
        ):
            raise RuntimeError(f"Missing {role} playback tools")
        print(f"{role}: playback tools installed; no game media preloaded", flush=True)


def request(cache, role, message):
    # No URL, shell command, user path or transport option comes from a guest.
    from guest import ssh, PROFILE

    family, name, ticket, groups = (
        message[k] for k in ("family", "name", "ticket", "groups")
    )
    if not all(
        isinstance(t, str) and re.fullmatch("[a-z0-9-]{1,40}", t)
        for t in (family, name)
    ):
        return
    if (
        family not in ("game", "ss", "elisp", "guide")
        or not isinstance(ticket, str)
        or not re.fullmatch("[a-f0-9]{32}", ticket)
    ):
        return
    port = PROFILE["roles"][role]["ssh"]

    def send(command, stream):
        ssh(
            port,
            command,
            stdin=stream,
            timeout=120,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    try:
        transfer(cache, send, family, name, groups, ticket)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        send(shlex.join([*PREFIX, "failed", family, name, ticket]), subprocess.DEVNULL)
