"""Extract only reviewed mixer packages into a versioned, private application tree."""

import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
import tempfile

PINS = Path(__file__).with_name("ubuntu-media.json")
BASE = Path("/opt/stean/packaged")
LINK = BASE / "mixer"
SHARE = Path("/usr/share/pavucontrol/pavucontrol.glade")


def packages(role):
    if role not in ("left", "right", "viewer"):
        raise ValueError("No audio mixer in this guest")
    rows = json.loads(PINS.read_bytes())
    output = {}
    for item in rows:
        name = item["package"]
        if role == "viewer" or item["use"] == "mixer":
            output[name + ".deb"] = item
    if "pavucontrol.deb" not in output or ("pulseaudio.deb" in output) != (
        role == "viewer"
    ):
        raise ValueError("Missing playback package")
    return output


def version(role):
    return (
        "audio-"
        + hashlib.sha256(
            json.dumps(packages(role), sort_keys=True).encode()
        ).hexdigest()[:24]
    )


def stage(remote, cache):
    from ui_deps import cached
    from payload import write_payload

    folder = cache / "mixer"
    folder.mkdir(mode=0o700, exist_ok=True)
    for role in ("viewer", "left", "right"):
        cmd = "sudo -n python3 -B /opt/stean/platform/audio_packages.py " + role
        if remote(role, cmd + " --check") == version(role):
            continue
        with tempfile.TemporaryFile() as stream:
            write_payload(
                stream,
                {key: cached(row, folder) for key, row in packages(role).items()},
            )
            stream.seek(0)
            if remote(role, cmd + " --stage", stream=stream, timeout=120) != version(
                role
            ):
                raise ValueError("The Xfce mixer did not install")


def unpack(stream, role, path):
    expected = packages(role)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        with tarfile.open(mode="r|gz", fileobj=stream) as archive:
            for member in archive:
                if (
                    not member.isfile()
                    or member.name not in expected
                    or member.size > 12 * 1024**2
                ):
                    raise ValueError("Unexpected audio package")
                row = expected.pop(member.name)
                data = archive.extractfile(member).read()
                if hashlib.sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError("Wrong audio package hash")
                file = Path(tmp) / member.name
                file.write_bytes(data)
                subprocess.run(["dpkg-deb", "-x", file, path], check=True)
        if expected:
            raise ValueError("Incomplete audio packages")


def check(root, role):
    bins = [root / "usr/bin/pavucontrol"]
    if role == "viewer":
        bins.extend(root / "usr/bin" / n for n in ["pactl", "pacat", "pulseaudio"])
    lib = root / "usr/lib/x86_64-linux-gnu"
    for app in bins:
        result = subprocess.check_output(
            ["ldd", app],
            env=dict(PATH="/usr/bin:/bin", LD_LIBRARY_PATH=f"{lib}:{lib}/pulseaudio"),
            text=True,
        )
        if "not found" in result:
            missing = ", ".join(
                line.split()[0] for line in result.splitlines() if "not found" in line
            )
            raise ValueError(
                f"Unresolved {role} dependencies for {app.name} ({missing})"
            )


def main(role, action):
    if (
        os.getuid() != 0
        or role != socket.gethostname().split(".")[0]
        or not Path("/opt/stean/.persistent-workstation").is_file()
        or action not in ("--stage", "--check")
    ):
        raise ValueError("Expected a managed playback guest")
    name = version(role)
    dest = BASE / name
    if LINK.is_symlink():
        previous = LINK.readlink()
        if previous.parent != BASE or not previous.name.startswith("audio-"):
            raise ValueError("An unrelated application owns the mixer link")
    elif LINK.exists():
        raise ValueError("An unrelated application owns the mixer path")
    if action == "--stage":
        os.umask(0o022)
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            incoming = Path(tmp) / "mixer"
            unpack(sys.stdin.buffer, role, incoming)
            check(incoming, role)
            if not dest.exists():
                incoming.replace(dest)
            link = Path(tmp) / "current"
            link.symlink_to(dest)
            link.replace(LINK)
        # This packaged GTK build uses a fixed UI resource path. Preserve any
        # distribution-provided copy and never replace a package-owned file.
        if not SHARE.exists() and not SHARE.is_symlink():
            SHARE.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            SHARE.symlink_to(LINK / "usr/share/pavucontrol/pavucontrol.glade")
    if LINK.is_symlink() and LINK.readlink() == dest and SHARE.is_file():
        check(dest, role)
        print(name)


if __name__ == "__main__":
    main(*sys.argv[1:])
