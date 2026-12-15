"""Install reviewed archives per user and launch a single offline title in a private mount."""

import argparse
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
CACHE = Path("/opt/stean/arcade-cache")
DATA = Path.home() / ".local/share/stean-arcade"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def media(key, cache):
    path = cache / key
    if path.is_symlink() or not path.is_file() or sha(path) != key:
        raise ValueError("Missing or damaged media. Run the Strix controller refresh.")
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
    if not dest.is_dir():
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


def install(family, name, cache=CACHE, base=DATA):
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (base / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        roots = [layer(keys, cache, base) for keys in layers(family, name)]
        state = base / "saves" / f"{family}-{name}"
        state.mkdir(parents=True, mode=0o700, exist_ok=True)
        if family == "game" and name in LOCK["roms"]:
            rom = LOCK["roms"][name]
            for file, key in [
                (Path(rom["path"]).name, rom["sha256"]),
                ("LICENSE", rom["licenseSHA256"]),
            ]:
                target = state / file
                if not target.exists() and not target.is_symlink():
                    with media(key, cache).open("rb") as inp, target.open("xb") as out:
                        shutil.copyfileobj(inp, out)
                if target.is_symlink() or sha(target) != key:
                    raise ValueError("Preserving a different local file")
    return roots, state


def program(family, name, variant=1):
    item = BOOKS[family][name]
    if family == "game":
        cmd = ["/usr/games/" + item["bin"], *item.get("args", [])]
        if item["bin"] == "mgba":
            cmd.append("-3")
        if item["bin"] == "mednafen":
            cmd.extend(["-gb.xscale", "3", "-gb.yscale", "3"])
        if item.get("rom"):
            cmd.append("/home/player/" + Path(LOCK["roms"][name]["path"]).name)
        return cmd
    if variant not in (1, 2, 3):
        raise ValueError("Pick a screensaver from 1 to 3")
    return [
        "/usr/libexec/xscreensaver/" + item["programs"][variant - 1],
        "-window",
        "-geometry",
        "720x480",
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
    return sandbox(roots, state, graphical, env) + program(family, name, variant)


if __name__ == "__main__":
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
