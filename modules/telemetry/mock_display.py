"""Run a named fixture on the operator's current Xfce workspace."""

import fcntl
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mock_sites
from fixtures import arcade
from mock_dash import local_display
from mock_sources import ROOT, entries, render, source

GUIDES = {"pdf": "PDF", "html": "HTML", "both": "PDF and HTML"}
GUIDE_ROOT = Path("/opt/stean/guide")
CONTROLLED = ("game", "ss", "js", "elisp", "img", *mock_sites.SITES)
CONTROLS = ("focus", "exit")
FAMILIES = (*CONTROLLED, "guide")
CLOSE_READERS = {
    "pdf-exit": ("pdf",),
    "html-exit": ("html",),
    "both-exit": ("pdf", "html"),
}


def parse(key):
    family, _, name = key.partition("-")
    if family not in FAMILIES or not re.fullmatch("[a-z0-9-]+", name):
        raise ValueError("Not a display fixture")
    if family in CONTROLLED and name in CONTROLS:
        return family, name, 1
    if family == "guide" and name in CLOSE_READERS:
        return family, name, 1
    variant = 1
    if family == "ss" and name[-2:] in ("-1", "-2", "-3"):
        name, variant = name[:-2], int(name[-1])
    if name not in (GUIDES if family == "guide" else entries(family)):
        raise ValueError("Unknown fixture")
    return family, name, variant


def title(key):
    family, name, variant = parse(key)
    if family in CONTROLLED and name in CONTROLS:
        return (
            "Return to" if name == "focus" else "Close"
        ) + f" the last .{family} window"
    if family == "guide":
        return (
            ("Close " if name in CLOSE_READERS else "")
            + "Fixture handbook · "
            + GUIDES[name.removesuffix("-exit")]
        )
    if family == "ss":
        return "XScreenSaver · " + arcade.BOOKS[family][name]["programs"][variant - 1]
    return entries(family)[name]["title"]


def message(key, role, output):
    family, name, _ = parse(key)
    state = output.strip().split()[-1:] or [""]
    if (family in CONTROLLED and name in CONTROLS) or (
        family == "guide" and name in CLOSE_READERS
    ):
        action = {
            "closed": "Closed the window.",
            "closing": "Requested a normal close. Check for a save prompt.",
            "focused": "Brought the window forward.",
            "absent": f"No open .{family} window here.",
            "manual": "This application needs its own quit key. Check the window.",
        }
        result = (
            action.get(state[0])
            if output.strip() == f"STEAN-APP {key} {role} {state[0]}"
            else None
        )
        label = title(key) if family == "guide" else f".{family} {name}"
        return f"**{label} · {role.upper()}**  \n" + (
            result or "Could not confirm the window state."
        )
    feedback = {
        "opened": "Opened on " + role.upper(),
        "focused": "Already open on " + role.upper(),
        "preparing": "Opening on "
        + role.upper()
        + ". First use can take a moment while Strix verifies the download.",
    }
    if (
        output.strip() != f"STEAN-APP {key} {role} {state[0]}"
        or state[0] not in feedback
    ):
        status = "Could not confirm launch. Check the desktop and try again."
    else:
        status = feedback[state[0]]
    if family in mock_sites.SITES:
        if (
            state[0] == "preparing"
            and output.strip() == f"STEAN-APP {key} {role} preparing"
        ):
            status = "Waiting for the published page on " + role.upper()
        return f"**{title(key)}**  \n{status}\n\n{entries(family)[name]['body']}\n\nUse `.{family} exit` or Alt+F4 to close the guest browser."
    if family in ("js", "elisp"):
        ext = "html" if family == "js" else "el"
        keys = (
            "Arrows · Space · P pause · R restart"
            if family == "js"
            else "Arrows · Space · r restart · q close"
        )
        return (
            f"**{title(key)}** · {status}\n\n{entries(family)[name]['body']}\n\n"
            f"{keys}. Export a copy in the guest shell.\n\n"
            f"```bash\npython3 /opt/stean/modules/telemetry/mock_sources.py {family} {name} > {name}.{ext}\n```"
        )
    if family in ("game", "ss"):
        return (
            status
            + "\n\n"
            + render(family, name)
            + f"\n\nUse `.{family} focus` to return or `.{family} exit` to close."
        )
    if family == "img":
        if status.startswith("Already open"):
            status = "Selected in the gallery on " + role.upper()
        return f"**{title(key)}**  \n{status}\n\n{entries(family)[name]['body']}\n\nUse ← and → to browse. Esc closes the gallery."
    return f"**{title(key)}**  \n{status}\n\nUse the PDF’s bookmarks or search the website by command and topic."


def runtime():
    return Path(f"/run/user/{os.getuid()}/stean-fixtures")


def terminal_size(name, width, height):
    if name == "2048":
        return "30x17", max(9, min(26, (width - 40) // 25, (height - 48) // 29))
    if name == "emacs":
        return "68x20", max(8, min(19, (width - 28) // 58, (height - 52) // 36))
    return "82x26", max(8, min(16, (width - 24) // 68, (height - 32) // 43))


def terminal(label, cmd, name=None):
    geometry, points = terminal_size(name, *arcade.dimensions(os.environ))
    return [
        "/usr/bin/xfce4-terminal",
        "--disable-server",
        "--hide-menubar",
        "--hide-toolbar",
        "--hide-scrollbar",
        "--dynamic-title-mode=none",
        "--title=" + label,
        f"--font=DejaVu Sans Mono {points}",
        "--geometry=" + geometry,
        "--color-bg=#0c1522",
        "--color-text=#dce9f7",
        "-x",
        *cmd,
    ]


def browser(page, folder):
    env = {
        **os.environ,
        "HOME": str(folder),
        "XDG_CACHE_HOME": str(folder / "cache"),
        "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
        "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
    }
    pulse = Path(f"/run/user/{os.getuid()}/pulse/native")
    if pulse.is_socket():
        env["PULSE_SERVER"] = "unix:" + str(pulse)
        cookie = Path.home() / ".config/pulse/cookie"
        if cookie.is_file():
            env["PULSE_COOKIE"] = str(cookie)
    return subprocess.Popen(
        ["/usr/bin/surf", "-a", "a", "-d", "-f", "-g", "-n", "-m", "-S", page.as_uri()],
        env=env,
    )


def reader(page):
    roots, state = arcade.install("guide", "pdf")
    cmd = arcade.sandbox(roots, state, True, os.environ)
    return subprocess.Popen(
        cmd + ["--ro-bind", str(page), "/guide.pdf", "/usr/bin/zathura", "/guide.pdf"]
    )


def emacs(page):
    roots, state = arcade.install("elisp", "emacs")
    cmd = arcade.sandbox(roots, state, False, os.environ)
    return cmd + [
        "--ro-bind",
        str(page),
        "/game.el",
        "/usr/bin/emacs-nox",
        "-Q",
        "-nw",
        "--eval",
        "(progn (menu-bar-mode -1) (setq inhibit-startup-message t))",
        "--load",
        "/game.el",
        "--eval",
        f"(with-current-buffer (window-buffer) (setq-local stean-{page.stem}-standalone t))",
    ]


def spawn(key, folder):
    family, name, variant = parse(key)
    py = "/usr/bin/python3"
    if family == "guide":
        for fmt, file in (("pdf", "stean-fixtures.pdf"), ("html", "index.html")):
            if name in (fmt, "both") and not (GUIDE_ROOT / file).is_file():
                raise FileNotFoundError("Guide is not installed")
        if name in ("pdf", "both"):
            yield reader(GUIDE_ROOT / "stean-fixtures.pdf")
        if name in ("html", "both"):
            yield browser(GUIDE_ROOT / "index.html", folder)
    elif family == "img":
        yield subprocess.Popen([py, "-B", str(ROOT / "img/gallery.py"), name])
    elif family in ("js", "elisp"):
        page = folder / (name + (".html" if family == "js" else ".el"))
        page.write_text(source(family, name)[2], encoding="utf-8")
        if family == "js":
            yield browser(page, folder)
        else:
            yield subprocess.Popen(terminal(title(key), emacs(page), "emacs"))
    else:
        game = family == "game"
        if game and arcade.BOOKS[family][name].get("kind") == "Terminal":
            arcade.install(family, name)
            cmd = [py, "-B", str(ROOT / "arcade.py"), "play", family, name]
            yield subprocess.Popen(terminal(title(key), cmd, name))
        else:
            cmd = arcade.command(family, name, variant)
            fds = arcade.inherited(cmd)
            try:
                yield subprocess.Popen(cmd, pass_fds=fds)
            finally:
                for fd in fds:
                    os.close(fd)


def windows():
    data = subprocess.check_output(["wmctrl", "-lpG"], text=True, timeout=3)
    return {
        p[0]: int(p[2])
        for line in data.splitlines()
        if len(p := line.split(None, 8)) >= 8 and p[1] != "-1"
    }


def place(windows, full):
    from mock_dash import Desktop

    sys.path.insert(0, str(ROOT.parents[1] / "monitoring"))
    import layout

    role = socket.gethostname().split(".")[0]
    index, size = Desktop(role, os.environ).workspace()
    w, h = map(int, size.split("x"))
    for i, wid in enumerate(windows):
        if full:
            mode = f"tile-{i}-{len(windows)}"
        else:
            box = layout.actual_frame(wid)
            mode = f"native-{box[2]}-{box[3]}" if box else ""
        if rect := layout.fixture_rect(mode, w, h):
            subprocess.run(
                [
                    "xprop",
                    "-id",
                    wid,
                    "-f",
                    "_STEAN_FIT",
                    "8u",
                    "-set",
                    "_STEAN_FIT",
                    mode,
                ],
                check=True,
                timeout=2,
            )
            layout.place(wid, (0, 0), (index, *rect))
        foreground(wid)


def mapped(child, before, progress, seconds=26):
    deadline = time.monotonic() + seconds
    while child.poll() is None and time.monotonic() < deadline:
        time.sleep(0.2)
        after = windows()
        fresh = {
            wid: pid
            for wid, pid in after.items()
            if wid not in before and not any(pid == p.pid for p in progress)
        }
        exact = [wid for wid, pid in fresh.items() if pid == child.pid]
        # Xlib games without EWMH PIDs and applications in private PID namespaces.
        fallback = [wid for wid, pid in fresh.items() if pid in (0, 1, 2, 3)]
        choices = exact or fallback
        if len(choices) == 1:
            time.sleep(0.24)
            if child.poll() is None and choices[0] in windows():
                return choices[0]
    raise RuntimeError("No window appeared")


def dialog(key, error=False):
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    sys.path.insert(0, str(ROOT.parents[1] / "monitoring"))
    from design import label, style

    win = Gtk.Window(
        title="Stean Deck · " + ("Launch notice" if error else "Preparing")
    )
    style(win)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_resizable(False)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
    box.add(label(title(key), "title"))
    if error:
        box.add(
            label(
                "Could not open this fixture. Check the workstation connection.",
                "warning",
            )
        )
        button = Gtk.Button(label="Close")
        button.connect("clicked", lambda *_: win.destroy())
        box.add(button)
    else:
        row = Gtk.Box(spacing=10)
        spin = Gtk.Spinner()
        spin.start()
        row.add(spin)
        row.add(label("Preparing the application and checking its files…", "accent"))
        box.add(row)
        GLib.timeout_add_seconds(320, lambda: win.destroy())
    win.add(box)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()


def select_art(wid, name):
    if name not in entries("img"):
        raise ValueError("No such artwork")
    subprocess.run(
        ["xprop", "-id", wid, "-f", "_STEAN_ART", "8u", "-set", "_STEAN_ART", name],
        check=True,
        timeout=2,
    )
    expected = f'_NET_WM_NAME(UTF8_STRING) = "Stean Studio · {name}"'
    for _ in range(20):
        title = subprocess.check_output(
            ["xprop", "-id", wid, "_NET_WM_NAME"], timeout=2, text=True
        ).strip()
        if title == expected:
            return True
        time.sleep(0.08)
    return False


def control_window(family, action, base, reader=None):
    """Address one visible, locked launch only. Never terminate an application."""
    if family in mock_sites.SITES:
        return mock_sites.window_action(family, action, base)
    if (
        family not in CONTROLLED
        and (family != "guide" or reader not in ("pdf", "html"))
    ) or action not in CONTROLS:
        raise ValueError("Unknown window action")
    candidates = (
        base.glob(f"{family}-*.lock") if family != "img" else base.glob("img.lock")
    )
    if family == "guide":
        candidates = base.glob("guide-" + reader + ".lock")
    for path in sorted(candidates, key=lambda f: f.stat().st_mtime_ns, reverse=True):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("r") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                continue  # An unlocked file can point at a recycled XID.
            except BlockingIOError:
                pass
            wid = lock.read(60).strip()
            if not re.fullmatch("0x[0-9a-f]+", wid) or wid not in windows():
                continue
            props = subprocess.check_output(
                ["xprop", "-id", wid, "_STEAN_LAUNCH", "WM_PROTOCOLS"],
                text=True,
                timeout=2,
            )
            if f'_STEAN_LAUNCH(UTF8_STRING) = "{path.stem}"' not in props.splitlines():
                continue
            if action == "focus" or "WM_DELETE_WINDOW" not in props:
                foreground(wid)
                path.touch()
                return "focused" if action == "focus" else "manual"
            subprocess.run(["wmctrl", "-ic", wid], check=True, timeout=2)
            for _ in range(12):
                time.sleep(0.08)
                if wid not in windows():
                    return "closed"
            return "closing"
    return "absent"


def guide_layout(base):
    """Retile a pair with independent lifetimes. Ignore stale and re-used XIDs."""
    with (base / "readers.layout").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        visible = windows()
        ids = []
        for fmt in ("pdf", "html"):
            marker = base / f"guide-{fmt}.lock"
            if marker.is_symlink() or not marker.is_file():
                continue
            with marker.open() as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    continue
                except BlockingIOError:
                    wid = stream.read(60).strip()
            if not re.fullmatch(r"0x[0-9a-f]+", wid) or wid not in visible:
                continue
            props = subprocess.check_output(
                ["xprop", "-id", wid, "_STEAN_LAUNCH"], text=True, timeout=2
            )
            if f'_STEAN_LAUNCH(UTF8_STRING) = "{marker.stem}"' in props.splitlines():
                ids.append(wid)
        if ids:
            place(ids, True)


def close_guides(name, base):
    results = [
        control_window("guide", "exit", base, fmt) for fmt in CLOSE_READERS[name]
    ]
    if "closed" in results and name != "both-exit":
        guide_layout(base)
    return next(
        state for state in ("manual", "closing", "closed", "absent") if state in results
    )


def foreground(wid):
    subprocess.run(["wmctrl", "-ia", wid], check=True, timeout=2)
    subprocess.run(["xdotool", "windowraise", wid], check=True, timeout=2)


def launch(key, ticket):
    family, name, _ = parse(key)
    base = runtime()
    base.mkdir(mode=0o700, exist_ok=True)
    notice = base / ticket

    def receipt(state):
        tmp = notice.with_suffix(".tmp")
        tmp.write_text(state)
        tmp.replace(notice)

    for old in base.iterdir():
        if re.fullmatch("[0-9a-f]{32}", old.name):
            try:
                if time.time() - old.stat().st_mtime > 600:
                    old.unlink(missing_ok=True)
            except OSError:
                pass
    if family == "guide" and name in CLOSE_READERS:
        receipt(close_guides(name, base))
        return
    if family in CONTROLLED and name in CONTROLS:
        receipt(control_window(family, name, base))
        return
    if family in mock_sites.SITES:
        try:
            receipt(mock_sites.request(key, ticket, base))
        except (OSError, ValueError, subprocess.SubprocessError):
            receipt("failed")
        return

    lock_name = family if family == "img" else key
    with (base / (lock_name + ".lock")).open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            ids = [
                wid
                for wid in lock.read().split()
                if re.fullmatch("0x[0-9a-f]+", wid) and wid in windows()
            ]
            if family == "img" and ids:
                try:
                    if not select_art(ids[0], name):
                        receipt("failed")
                        return
                except (OSError, subprocess.SubprocessError):
                    receipt("failed")
                    return
            for wid in ids:
                foreground(wid)
                os.utime(lock.fileno())
            if ids and family == "guide":
                guide_layout(base)
                foreground(ids[0])
            receipt("focused" if ids else "preparing")
            return
        lock.seek(0)
        lock.truncate()
        receipt("preparing")
        apps = []
        ids = []
        overlay = []

        def progress():
            overlay.append(
                subprocess.Popen([sys.executable, "-B", __file__, "--progress", key])
            )

        timer = threading.Timer(1.75, progress)
        timer.start()
        failed = False
        try:
            with tempfile.TemporaryDirectory(dir=base) as temp:
                try:
                    before = windows()
                    for child in spawn(key, Path(temp)):
                        apps.append(child)
                        wid = mapped(child, before, overlay)
                        before[wid] = child.pid
                        ids.append(wid)
                    if family in (*CONTROLLED, "guide"):
                        subprocess.run(
                            [
                                "xprop",
                                "-id",
                                ids[0],
                                "-f",
                                "_STEAN_LAUNCH",
                                "8u",
                                "-set",
                                "_STEAN_LAUNCH",
                                lock_name,
                            ],
                            check=True,
                            timeout=2,
                        )
                    lock.write(" ".join(ids))
                    lock.flush()
                    place(
                        ids,
                        family in ("guide", "js", "elisp", "img")
                        or (
                            family == "game"
                            and key != "game-2048"
                            and arcade.BOOKS[family][parse(key)[1]].get("kind")
                            == "Terminal"
                        ),
                    )
                    if family == "guide":
                        guide_layout(base)
                    receipt("opened")
                except (
                    RuntimeError,
                    OSError,
                    subprocess.SubprocessError,
                    ValueError,
                    KeyError,
                ):
                    failed = True
                    receipt("failed")
                finally:
                    timer.cancel()
                    timer.join()
                    for child in overlay:
                        if child.poll() is None:
                            child.terminate()
                        child.wait()
                if failed and not any(child.poll() is None for child in apps):
                    dialog(key, True)
                for child in apps:
                    child.wait()
        finally:
            if not failed and not apps:
                receipt("failed")
            if notice.exists() and time.time() - notice.stat().st_mtime > 8:
                notice.unlink(missing_ok=True)


def request(key):
    parse(key)
    if key == "guide-both":
        if not all(
            (GUIDE_ROOT / path).is_file()
            for path in ("index.html", "stean-fixtures.pdf")
        ):
            return "unavailable"
        with ThreadPoolExecutor(max_workers=2) as pool:
            states = list(pool.map(request, ("guide-pdf", "guide-html")))
        if any(state not in ("opened", "focused", "preparing") for state in states):
            return "unavailable"
        return (
            "preparing"
            if "preparing" in states
            else "focused"
            if states == ["focused"] * 2
            else "opened"
        )
    return desktop_request(key, Path(__file__).resolve())


def desktop_request(key, script, *, timeout=6):
    """Launch a validated desktop operation and wait for a content-free receipt."""
    env = local_display()
    ticket = uuid.uuid4().hex
    env.update(
        USER="operator",
        LOGNAME="operator",
        LANG="C.UTF-8",
        NO_AT_BRIDGE="1",
        DBUS_SESSION_BUS_ADDRESS="unix:path=" + env["XDG_RUNTIME_DIR"] + "/bus",
    )
    # Use the desktop's existing tmux server. No new daemon or listening port.
    cmd = [
        "/usr/bin/env",
        "-i",
        *(f"{k}={v}" for k, v in env.items()),
        "/usr/bin/python3",
        "-B",
        str(script),
        "--launch",
        key,
        ticket,
    ]
    subprocess.run(
        [
            "tmux",
            "-N",
            "-L",
            "default",
            "run-shell",
            "-b",
            "-t",
            "codex-agents:",
            "exec " + shlex.join(cmd) + " >/dev/null 2>&1",
        ],
        check=True,
        timeout=3,
        env=env,
    )
    ack = runtime() / ticket
    until = time.monotonic() + timeout
    status = "unavailable"
    while time.monotonic() < until:
        time.sleep(0.1)
        if ack.is_file():
            status = ack.read_text()
            if status != "preparing":
                break
    if status != "preparing":
        try:
            ack.unlink(missing_ok=True)
        except OSError:
            pass
    return status


if __name__ == "__main__":
    os.umask(0o077)
    role = socket.gethostname().split(".")[0]
    if role not in ("left", "right"):
        sys.exit("Use on an enrolled Stean guest")
    if (
        len(sys.argv) == 4
        and sys.argv[1] == "--launch"
        and re.fullmatch("[a-f0-9]{32}", sys.argv[3])
    ):
        launch(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "--progress":
        dialog(sys.argv[2])
    else:
        key = sys.argv[1]
        try:
            state = request(key)
        except (OSError, ValueError, subprocess.SubprocessError):
            state = "unavailable"
        print(f"STEAN-APP {key} {role} {state}")
