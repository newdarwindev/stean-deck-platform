"""Open approved GitHub Pages views in the requesting guest's graphical session."""

import fcntl
import json
import os
from pathlib import Path
import re
import select
import socket
import subprocess
import sys
import tempfile
import time

from mock_dash import local_display
from mock_sources import entries
from mock_speech import FOLDER, send

SITES = ("spindle", "mlabs")
HOST = "newdarwindev.github.io"
ORIGIN = "https://" + HOST
FAMILIES = (
    "runspindle-demo",
    "runspindle-demo-suite",
    "runspindle_for_bloomberg",
    "meeting-lab-demo",
    "meeting-runspindle-demo",
)


def address(key, port):
    if not isinstance(key, str) or not 40200 <= port <= 59800:
        raise ValueError("Invalid site request")
    family, _, name = key.partition("-")
    if family not in SITES or name not in entries(family):
        raise ValueError("Unknown site")
    page = entries(family)[name]["body"]
    if not any(page.startswith(ORIGIN + "/" + project + "/") for project in FAMILIES):
        raise ValueError("Expected a published project page")
    return page.replace(ORIGIN, ORIGIN + ":" + str(port), 1)


def valid(key, tag):
    if not isinstance(tag, str) or not re.fullmatch("[a-f0-9]{32}", tag):
        return False
    try:
        address(key, 40200)
        return True
    except ValueError:
        return False


def browser(env, folder, url):
    hosts = folder / "hosts"
    hosts.write_text("127.0.0.1 localhost " + HOST + "\n")
    # Directly published visual references use WebKit's image document.
    # Center those only. Leave the actual apps and their own CSS untouched.
    style = folder / "published.css"
    style.write_text(
        "body:has(>img:only-child[src*='/meeting-lab-demo/assets/'][src$='.webp']) {"
        "margin:0!important; height:100vh!important; display:grid!important;"
        "place-items:center!important; background:#0c121c!important}"
        "body>img:only-child[src*='/meeting-lab-demo/assets/'][src$='.webp'] {"
        "width:100vw!important; height:100vh!important; object-fit:contain!important;"
        "margin:0!important; max-height:none!important; max-width:none!important}"
    )
    private = {
        **env,
        "HOME": str(folder),
        "XDG_CACHE_HOME": str(folder / "cache"),
        "XDG_RUNTIME_DIR": str(folder),
        "NO_AT_BRIDGE": "1",
        "GSETTINGS_BACKEND": "memory",
        "WEBKIT_DISABLE_COMPOSITING_MODE": "1",
        "WEBKIT_DISABLE_DMABUF_RENDERER": "1",
    }
    auth = env["XAUTHORITY"]
    # Only this browser sees the temporary hosts entry. Preserve TLS, certificates
    # and WebKit's sandbox, with no persistent cookie jar or dashboard profile.
    cmd = [
        "bwrap",
        "--die-with-parent",
        "--ro-bind",
        "/",
        "/",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--ro-bind",
        str(hosts),
        "/etc/hosts",
        "--tmpfs",
        "/home",
        "--tmpfs",
        "/run",
        "--bind",
        str(folder),
        str(folder),
        "--ro-bind",
        auth,
        auth,
        "--tmpfs",
        "/tmp",
        "--ro-bind",
        "/tmp/.X11-unix",
        "/tmp/.X11-unix",
        "--",
        "/usr/bin/surf",
        "-w",
        "-F",
        "-T",
        "-x",
        "-a",
        "a",
        "-d",
        "-g",
        "-n",
        "-M",
        "-C",
        str(style),
        "-S",
        url,
    ]
    return subprocess.Popen(
        cmd,
        cwd="/",
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=private,
    )


def control(env, *cmd):
    return subprocess.check_output(
        cmd, env=env, text=True, timeout=3, stderr=subprocess.DEVNULL
    )


def navigate(env, key, wid, port):
    if not re.fullmatch("[0-9]{1,10}", wid):
        raise ValueError("Bad window")
    url = address(key, port)

    def props():
        return control(
            env, "xprop", "-id", wid, "_SURF_URI", "_NET_WM_STATE", "_NET_WM_NAME"
        )

    prefix = f'_SURF_URI(UTF8_STRING) = "{ORIGIN}:{port}/'
    original = props()
    if prefix not in original:
        raise ValueError("Unexpected browser")
    if '"' + url + '"' not in original:
        control(
            env, "xprop", "-id", wid, "-f", "_SURF_GO", "8u", "-set", "_SURF_GO", url
        )
    control(env, "wmctrl", "-ir", wid, "-b", "add,fullscreen")
    control(env, "wmctrl", "-ia", wid)
    until = time.monotonic() + 6
    while time.monotonic() < until:
        value = props()
        if (
            '"' + url + '"' in value
            and "_NET_WM_STATE_FULLSCREEN" in value
            and re.search(
                r'_NET_WM_NAME\(UTF8_STRING\) = "[a-zA-Z@]+:T \| (?!https?:|404|about:blank).+',
                value,
            )
        ):
            control(
                env,
                "xprop",
                "-id",
                wid,
                "-f",
                "_STEAN_LAUNCH",
                "8u",
                "-set",
                "_STEAN_LAUNCH",
                key,
            )
            return "opened"
        time.sleep(0.16)
    return "failed"


def window_action(family, action, base):
    if family not in SITES or action not in ("exit", "focus"):
        raise ValueError("Not a site control")
    env = local_display()
    state = base / "pages.window"
    with (base / "pages.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            wid, port = state.read_text().split()
            if not re.fullmatch("[0-9]{1,10}", wid):
                return "absent"
            props = control(
                env, "xprop", "-id", wid, "_SURF_URI", "_STEAN_LAUNCH", "WM_PROTOCOLS"
            )
            tag = re.search(
                r'^_STEAN_LAUNCH\(UTF8_STRING\) = "([a-z0-9-]+)"$', props, re.M
            )
            if not tag or tag[1].partition("-")[0] != family:
                return "absent"
            url = address(tag[1], int(port))
            if f'_SURF_URI(UTF8_STRING) = "{url}"' not in props.splitlines():
                return "absent"
            if action == "focus":
                control(env, "wmctrl", "-ia", wid)
                return "focused"
            if "WM_DELETE_WINDOW" not in props:
                return "manual"
            control(env, "wmctrl", "-ic", wid)
            for _ in range(18):
                if not state.exists():
                    return "closed"
                time.sleep(0.08)
            return "closing"
        except (OSError, ValueError, subprocess.SubprocessError):
            return "absent"


def request(key, ticket, base):
    if not valid(key, ticket):
        raise ValueError("Invalid request")
    env = local_display()
    state = base / "pages.window"
    with (base / "pages.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if state.is_file():
            try:
                wid, port = state.read_text().split()
                return navigate(env, key, wid, int(port))
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
        ask = json.dumps(dict(site=key, tag=ticket)).encode() + b"\n"
        if not send(FOLDER, ask):
            return "failed"
        until = time.monotonic() + 8
        ack = base / ("pages." + ticket)
        while time.monotonic() < until:
            time.sleep(0.1)
            if ack.is_file():
                result = ack.read_text()
                ack.unlink(missing_ok=True)
                return result if result == "opened" else "failed"
    return "failed"


def visit(key, ticket, port):
    if not valid(key, ticket) or socket.gethostname().split(".")[0] not in (
        "left",
        "right",
    ):
        raise ValueError("Expected an enrolled guest")
    env = local_display()
    base = Path(env["XDG_RUNTIME_DIR"]) / "stean-fixtures"
    state = base / "pages.window"
    result = base / ("pages." + ticket)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        folder = Path(tmp)
        app = browser(env, folder, address(key, port))
        try:
            if not select.select([app.stdout], [], [], 5)[0]:
                return
            wid = app.stdout.readline(24).decode("ascii").strip()
            if not re.fullmatch("[0-9]{1,10}", wid):
                return
            # surf prints the XID slightly before setting _SURF_URI.
            for _ in range(30):
                if "_SURF_URI(UTF8_STRING)" in control(
                    env, "xprop", "-id", wid, "_SURF_URI"
                ):
                    break
                time.sleep(0.08)
            status = navigate(env, key, wid, port)
            if status != "opened":
                return
            pending = folder / "ready"
            pending.write_text(f"{wid} {port}")
            pending.replace(state)
            pending.write_text(status)
            pending.replace(result)
            while app.poll() is None:
                # Losing this specific forwarding channel invalidates the page.
                if select.select([0], [], [], 0.7)[0]:
                    break
        finally:
            state.unlink(missing_ok=True)
            if app.poll() is None:
                app.terminate()
                try:
                    app.wait(3)
                except subprocess.TimeoutExpired:
                    app.kill()
                    app.wait()
            app.stdout.close()
            result.unlink(missing_ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) != 5 or sys.argv[1] != "--visit":
        sys.exit(2)
    visit(sys.argv[2], sys.argv[3], int(sys.argv[4]))
