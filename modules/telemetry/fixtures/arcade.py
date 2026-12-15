"""Fetch a title on demand. Install privately and retain no download archives."""

import argparse
from contextlib import contextmanager
import sys
import stat
import tarfile
import time
import uuid
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
LOCK = json.loads((ROOT / "arcade-lock.json").read_text())
BOOKS = {k: json.loads((ROOT / k / "index.json").read_text()) for k in ("game", "ss")}
CACHE = None
DATA = Path.home() / ".local/share/stean-arcade"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def media(key, cache):
    path = cache / key
    if path.is_symlink() or not path.is_file() or sha(path) != key:
        raise ValueError("Missing or damaged package. Retry the download.")
    return path


def packages(family, name):
    if family == "guide" and name == "pdf":
        return LOCK["groups"]["zathura"]
    if family == "elisp" and name == "emacs":
        return LOCK["groups"]["emacs-nox"]
    if family == "sound" and name == "playback":
        return LOCK["groups"]["pulseaudio"]
    item = BOOKS[family][name]
    if family == "game":
        return LOCK["groups"][item["pkg"]]
    return sorted(
        {key for p in item["programs"] for key in LOCK["groups"][LOCK["savers"][p]]}
    )


def layers(family, name):
    # Share the large codec and graphics dependencies without installing any host
    # packages. Isolate each program's data files and preserve its save directory.
    required = packages(family, name)
    app = [p for p in required if not p.startswith(("lib", "fonts-"))]
    libs = [p for p in required if p not in app]
    if not libs:
        return [app]
    return [libs, app]


def layer_id(keys):
    return hashlib.sha256(
        "".join(LOCK["packages"][k]["sha256"] for k in keys).encode()
    ).hexdigest()[:24]


def layer(keys, cache, base):
    dest = base / "layers" / layer_id(keys)
    if not (dest / "usr").is_dir():
        dest.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as temp:
            new = Path(temp) / "new"
            for key in keys:
                deb = media(LOCK["packages"][key]["sha256"], cache)
                subprocess.run(
                    ["/usr/bin/dpkg-deb", "-x", deb, new], check=True, timeout=60
                )
            if not (new / "usr").is_dir():
                raise ValueError("Expected a /usr payload")
            # No postinst scripts and no system file capabilities.
            for path in new.rglob("*"):
                if (
                    not path.is_symlink()
                    and path.is_file()
                    and path.stat().st_mode & 0o6000
                ):
                    path.chmod(path.stat().st_mode & 0o0777)
            new.rename(dest)
    return dest


def groups(family, name):
    result = {
        layer_id(keys): [LOCK["packages"][key]["sha256"] for key in keys]
        for keys in layers(family, name)
    }
    if family == "game" and name in LOCK["roms"]:
        rom = LOCK["roms"][name]
        result["rom"] = [rom["sha256"], rom["licenseSHA256"]]
    return result


def missing(family, name, base):
    return [
        key
        for key in groups(family, name)
        if key != "rom" and not (base / "layers" / key / "usr").is_dir()
    ]


def ticket_path(ticket, base):
    if not re.fullmatch("[0-9a-f]{32}", ticket):
        raise ValueError("Invalid delivery ID")
    path = base / "incoming" / ticket
    meta = path.lstat()
    if (
        not stat.S_ISDIR(meta.st_mode)
        or meta.st_uid != os.getuid()
        or meta.st_mode & 0o077
    ):
        raise ValueError("Wrong request directory")
    return path


def receive(stream, directory, allowed):
    seen = set()
    with tarfile.open(fileobj=stream, mode="r|") as bundle:
        for entry in bundle:
            if (
                not entry.isreg()
                or entry.name not in allowed
                or entry.name in seen
                or entry.size > 96 * 1024 * 1024
            ):
                raise ValueError("Unexpected package data")
            target = directory / entry.name
            with bundle.extractfile(entry) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            media(entry.name, directory)
            seen.add(entry.name)
    if not seen:
        raise ValueError("Empty delivery")


def deliver(family, name, ticket, failed=False, base=DATA):
    catalog = groups(family, name)
    allowed = set().union(*catalog.values())
    if ticket == "audio" and (family, name) == ("sound", "playback"):
        base.mkdir(exist_ok=True, parents=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            receive(sys.stdin.buffer, Path(tmp), allowed)
            install(family, name, Path(tmp), base)
        return
    folder = ticket_path(ticket, base)
    if failed:
        (folder / "failed").touch(exist_ok=False)
        return
    receive(sys.stdin.buffer, folder, allowed)
    (folder / "ok").touch(exist_ok=False)


def download(family, name, requested, base, folder, seconds=300):
    ticket = folder.name
    if ticket_path(ticket, base) != folder:
        raise ValueError("Unexpected request ID")
    message = (
        json.dumps(
            dict(ticket=ticket, groups=requested, family=family, name=name)
        ).encode()
        + b"\n"
    )
    fifo = Path("/run/stean-media/requests")
    if not fifo.is_fifo():
        raise RuntimeError("Open the Strix workstation to fetch this package")
    fd = os.open(fifo, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        mode = os.fstat(fd)
        if (
            not stat.S_ISFIFO(mode.st_mode)
            or mode.st_uid != os.getuid()
            or mode.st_mode & 0o077
        ):
            raise RuntimeError("Missing delivery channel")
        if len(message) > os.fpathconf(fd, "PC_PIPE_BUF") or os.write(
            fd, message
        ) != len(message):
            raise RuntimeError("Cannot send request")
    finally:
        os.close(fd)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if (folder / "ok").is_file():
            return
        if (folder / "failed").is_file():
            raise RuntimeError("Package unavailable from repository")
        time.sleep(0.2)
    raise TimeoutError("The Strix package transfer timed out")


@contextmanager
def fetched(family, name, requested, base, cache):
    if cache is not None or not requested:
        yield cache
        return
    incoming = base / "incoming"
    incoming.mkdir(mode=0o700, exist_ok=True)
    folder = incoming / uuid.uuid4().hex
    folder.mkdir(mode=0o700)
    try:
        download(family, name, requested, base, folder)
        yield folder
    finally:
        shutil.rmtree(folder)


# Debian Nestopia 1.53.1 (FLTK) supplies menu shortcuts but no controller.
# X11 keysyms for the arrows, Enter, Backspace, X/Z and S/A.
NES_PAD = """[nespad1]
up = 65362
down = 65364
left = 65361
right = 65363
start = 65293
select = 65288
a = 120
b = 122
turboa = 115
turbob = 97
"""


def first_pad(state):
    directory = state / ".config/nestopia"
    if (state / ".config").is_symlink() or directory.is_symlink():
        raise ValueError("Invalid game settings directory")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with (directory / "input.conf").open("x") as stream:
            stream.write(NES_PAD)
    except FileExistsError:
        # Even an empty mapping may have been chosen by the player.
        pass


def install(family, name, cache=CACHE, base=DATA):
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (base / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        required = missing(family, name, base)
        with fetched(family, name, required, base, cache) as source:
            roots = [layer(keys, source, base) for keys in layers(family, name)]
        state = base / "saves" / f"{family}-{name}"
        state.mkdir(parents=True, mode=0o700, exist_ok=True)
        if (family, name) == ("game", "falling"):
            first_pad(state)
    return roots, state


def transient_rom(name, base, cache):
    # bwrap consumes the open descriptors after the verified temporary
    # downloads have been unlinked. Only emulator settings and saves persist.
    rom = LOCK["roms"][name]
    args = []
    with fetched("game", name, ["rom"], base, cache) as temp:
        files = [
            (media(rom[key], temp), target)
            for key, target in [
                ("sha256", Path(rom["path"]).name),
                ("licenseSHA256", "ROM-LICENSE"),
            ]
        ]
        for path, target in files:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            os.set_inheritable(fd, True)
            args += ["--ro-bind-data", str(fd), "/run/player/" + target]
    return args


def inherited(args):
    return tuple(
        int(args[i + 1]) for i, flag in enumerate(args) if flag == "--ro-bind-data"
    )


def dimensions(env):
    try:
        size = subprocess.check_output(
            ["xdotool", "getdisplaygeometry"],
            text=True,
            env=env,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        width, height = map(int, size.split())
        return width, height
    except (OSError, ValueError, subprocess.SubprocessError):
        return 800, 600


def program(family, name, variant=1, size=(800, 600)):
    width, height = size
    item = BOOKS[family][name]
    if family == "game":
        cmd = ["/usr/games/" + item["bin"], *item.get("args", [])]
        scale = str(max(1, min(5, (width - 32) // 160, (height - 42) // 144)))
        if item["bin"] == "mgba":
            cmd.append("-" + scale)
        if item["bin"] == "mednafen":
            cmd.extend(["-gb.xscale", scale, "-gb.yscale", scale])
        if item.get("rom"):
            cmd.append("/run/player/" + Path(LOCK["roms"][name]["path"]).name)
        return cmd
    if variant not in (1, 2, 3):
        raise ValueError("Pick a screensaver from 1 to 3")
    return [
        "/usr/libexec/xscreensaver/" + item["programs"][variant - 1],
        "-window",
        "-geometry",
        f"{min(850, width - 40)}x{min(572, height - 60)}",
    ]


def sandbox(roots, state, graphical, env):
    cmd = [
        "/usr/bin/bwrap",
        "--die-with-parent",
        "--unshare-all",
        "--clearenv",
        "--overlay-src",
        "/usr",
    ]
    for root in roots:
        cmd += ["--overlay-src", str(root / "usr")]
    cmd += [
        "--ro-overlay",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        "/etc",
        "/etc",
        "--bind",
        str(state),
        "/home/player",
        "--chdir",
        "/home/player",
        "--dir",
        "/var/games",
        "--dir",
        "/run/player",
    ]
    values = dict(
        HOME="/home/player",
        USER="player",
        PATH="/usr/games:/usr/bin:/bin",
        XDG_RUNTIME_DIR="/run/player",
        TERM="xterm-256color",
        LANG="C.UTF-8",
        LIBGL_ALWAYS_SOFTWARE="1",
        LP_NUM_THREADS="1",
        DBUS_SESSION_BUS_ADDRESS="unix:path=/run/player/no-bus",
        GTK_USE_PORTAL="0",
        SDL_VIDEO_X11_NET_WM_BYPASS_COMPOSITOR="0",
        SDL_VIDEO_X11_XRANDR="0",
        OPENBLAS_NUM_THREADS="1",
        LD_LIBRARY_PATH="/usr/lib/x86_64-linux-gnu/blas:/usr/lib/x86_64-linux-gnu/lapack",
    )
    # Private score files replace shared post-install score tables.
    scores = state / "scores"
    scores.mkdir(mode=0o700, exist_ok=True)
    cmd += ["--bind", str(scores), "/var/games"]
    if (roots[-1] / "usr/games/xjump").exists():
        (scores / "xjump").mkdir(exist_ok=True)
        (scores / "xjump/highscores").touch(exist_ok=True)
    if graphical:
        display = env.get("DISPLAY", "")
        match = re.fullmatch(r":(\d+)(?:\.\d+)?", display)
        if not match:
            raise ValueError("Open a terminal on your Stean desktop first")
        sock = "/tmp/.X11-unix/X" + match[1]
        auth = env.get("XAUTHORITY") or str(Path.home() / ".Xauthority")
        cmd += ["--ro-bind", sock, sock, "--ro-bind", auth, "/run/player/Xauthority"]
        values.update(DISPLAY=display, XAUTHORITY="/run/player/Xauthority")
    pulse = Path(f"/run/user/{os.getuid()}/pulse/native")
    if pulse.is_socket():
        cmd += ["--ro-bind", str(pulse), "/run/player/pulse/native"]
        values.update(
            PULSE_SERVER="unix:/run/player/pulse/native",
            SDL_AUDIODRIVER="pulse",
            ALSOFT_DRIVERS="pulse",
        )
        cookie = Path.home() / ".config/pulse/cookie"
        if cookie.is_file():
            cmd += ["--ro-bind", str(cookie), "/run/player/cookie"]
            values["PULSE_COOKIE"] = "/run/player/cookie"
    else:
        values.update(SDL_AUDIODRIVER="dummy", ALSOFT_DRIVERS="null")
    for key, value in values.items():
        cmd += ["--setenv", key, value]
    return cmd


def command(family, name, variant=1, cache=CACHE, base=DATA, env=None):
    roots, state = install(family, name, cache, base)
    env = dict(os.environ if env is None else env)
    graphical = BOOKS[family][name].get("kind") != "Terminal"
    if graphical and not env.get("DISPLAY"):
        import sys

        sys.path.insert(0, str(ROOT.parent))
        from mock_dash import local_display

        env.update(local_display())
    cmd = sandbox(roots, state, graphical, env)
    if family == "game" and name in LOCK["roms"]:
        cmd += transient_rom(name, base, cache)
    return cmd + program(
        family, name, variant, dimensions(env) if graphical else (800, 600)
    )


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 4 and sys.argv[1] == "missing":
        print(json.dumps(missing(*sys.argv[2:], DATA)))
        sys.exit(0)
    if len(sys.argv) == 5 and sys.argv[1] in ("receive", "failed"):
        deliver(*sys.argv[2:], failed=sys.argv[1] == "failed")
        sys.exit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "play"))
    parser.add_argument("family", choices=tuple(BOOKS))
    parser.add_argument("name")
    parser.add_argument("variant", nargs="?", default=1, type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    os.umask(0o077)
    if args.name not in BOOKS[args.family]:
        parser.error("Unknown selection")
    if args.action == "install":
        install(args.family, args.name)
        print(BOOKS[args.family][args.name]["title"], "· installed")
    else:
        argv = command(args.family, args.name, args.variant)
        os.execv(argv[0], argv)
