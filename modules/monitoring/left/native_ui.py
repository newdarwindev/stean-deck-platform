"""Load the verified desktop-dashboard checkout, with per-workspace Xfce placement."""

from functools import lru_cache
import importlib.util
import os
from pathlib import Path
import select
import shutil
import subprocess
import time
from urllib.parse import urlsplit
from pages import host_css

SOURCE = Path(__file__).resolve().parents[3] / "packaged/desktop-dashboard"


@lru_cache(maxsize=2)
def package(name="dashboard"):
    if name not in ("dashboard", "live_status"):
        raise ValueError("Unexpected dashboard module")
    spec = importlib.util.spec_from_file_location(
        "stean_upstream_" + name, SOURCE / (name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def geometry(w, h, layout):
    # Stacked surf panes give the two native tables enough horizontal space.
    if w < 1000:
        return [
            (y, x, height, width)
            for x, y, width, height in layout((0, 0, h, w), [55, 45], gap=0)
        ]
    return layout((0, 0, w, h), [55, 45], gap=0)


def write_hub(state, urls, board, overview):
    sources = (
        ("Conversations", "Sessions and individual turns", urls["sessions"]),
        ("Diagnostics", "Filtered telemetry and tool events", urls["diagnostics"]),
        ("Homarr", "Stean-status board", board),
        ("Tokscale", "Device totals and submissions", overview),
        (
            "Cluster health",
            "Workloads, storage and queues",
            (state / "report.html").as_uri(),
        ),
    )
    config = {
        "links": [
            dict(
                name=name,
                id=str(index),
                url=url,
                description=desc,
                status="Local report" if url.startswith("file:") else "Private HTTPS",
            )
            for index, (name, desc, url) in enumerate(sources)
        ]
    }
    # Render the real dashboard hub in a staging directory, then publish atomically.
    staging = state / "desktop-dashboard"
    staging.mkdir(mode=0o700, exist_ok=True)
    package().write_hub(staging, config, {})
    path = staging / "home.html"
    html = path.read_text()
    css = """<style>
body{margin:0 auto;max-width:1260px;padding:clamp(11px,2vw,20px);font:14px/1.4 'DejaVu Sans',sans-serif;background:#0c1522}
h1{color:#dce9f7;font-size:21px;font-weight:700}p,footer{color:#aac0da;font-size:12px;margin:6px 0}
main{gap:9px;margin:12px 0;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr))}
a{min-width:0;padding:11px 13px;gap:3px;background:#142337;border-color:@quiet@;border-radius:8px}
strong{font-size:16px;font-weight:700}small{font-size:12px;color:#bdcfe3}span{font-size:12px;color:#75e7ba}
a:hover,a:focus{border-color:@edge@;outline:1px solid @edge@;background:#1a334a}
</style>"""
    html = html.replace("</style>", "</style>" + host_css(css), 1)
    # These are links, not probes. Only the report displays verified service status.
    html = html.replace("Local connection check:", "Local links updated")
    html = html.replace('<meta http-equiv="refresh" content="30">', "")
    path.write_text(html)
    path.replace(state / "home.html")


def browser_path(root, display, name):
    # logind reports :10, while Xfce exports :10.0 for the same screen.
    return root / f"stean-browser-{display.removesuffix('.0')}-{name}.cookies"


def heavy(url):
    parsed = urlsplit(url)
    return parsed.netloc == "localhost:8443" or (
        parsed.netloc == "localhost:8444" and parsed.path.startswith("/boards/")
    )


def make_pane(config, name, url, runtime, urls, conn, home):
    """Use the packaged browser lifecycle without a sticky desktop window.

    The upstream default is an all-workspaces background. Our toolbar owns Xfce
    workspace 3 and both windows, so attach only navigation and keyboard hooks.
    """
    source = package()
    from Xlib import X, XK, Xatom
    from Xlib.protocol import event

    class WorkspaceWindow(source.DesktopWindow):
        def __init__(self, identifier):
            self.X, self.Xatom, self.event = X, Xatom, event
            self.display = conn
            self.root = conn.screen().root
            self.window = conn.create_resource_object("window", identifier)
            self.home_key = conn.keysym_to_keycode(XK.string_to_keysym("Home"))
            for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                self.window.grab_key(
                    self.home_key,
                    X.ControlMask | X.Mod1Mask | X.ShiftMask | lock,
                    False,
                    X.GrabModeAsync,
                    X.GrabModeAsync,
                )
            conn.flush()

        def placement(self):
            # The layout manager subtracts actual Xfwm borders and a toolbar.
            pass

    class Pane(source.BrowserPane):
        def __init__(self):
            super().__init__(
                {"link": name, "langfuse_refresh_ms": 30000, "zoom": 0.85},
                int(name == "sessions"),
                [55, 45],
                runtime,
                home,
                subprocess.DEVNULL,
            )
            self.url = url
            self.name = name
            self.cookie = browser_path(runtime, os.environ["DISPLAY"], name)
            self.script = self.cookie.with_suffix(".js")
            self.script.write_text(
                "\n".join(
                    source.langfuse_preferences(
                        target, self.spec["langfuse_refresh_ms"]
                    )
                    for target in urls.values()
                )
            )
            self.script.chmod(0o600)
            self.last_attempt = 0

        @property
        def xid(self):
            return hex(self.window.window.id) if self.window else None

        def close(self):
            if self.child:
                try:
                    super().close()
                except ProcessLookupError:
                    self.child.wait(timeout=3)
                self.child.stdout.close()
            self.child = self.window = None

        def start(self, records, prefer_home=False):
            self.close()
            self.last_attempt = time.monotonic()
            shutil.copyfile(config / (name + ".cookies"), self.cookie)
            self.cookie.chmod(0o600)
            # Keep the two login sessions distinct. Let Langfuse refresh its own
            # tables. SIGHUP would unload both JavaScript applications every 30s.
            self.child = source.spawn(
                [
                    "surf",
                    "-w",
                    "-f",
                    "-T",
                    "-x",
                    "-g",
                    "-n",
                    "-B",
                    "-D",
                    "-a",
                    "@",
                    "-z",
                    str(self.spec["zoom"]),
                    "-c",
                    str(self.cookie),
                    "-r",
                    str(self.script),
                    self.url,
                ],
                stdout=subprocess.PIPE,
                stderr=self.log,
                text=True,
            )

        def supervise(self, now):
            if self.child is None:
                if not self.last_attempt or now - self.last_attempt >= 15:
                    self.start([])
            elif self.child.poll() is not None:
                self.close()
                self.last_attempt = now
            elif not self.window:
                if select.select([self.child.stdout], [], [], 0)[0]:
                    value = self.child.stdout.readline().strip()
                    if value.isdecimal():
                        self.window = WorkspaceWindow(int(value))
                if not self.window and now - self.last_attempt >= 20:
                    self.close()
            # Keys must be dispatched once from the common X connection.

        def change(self, uri):
            uri = uri or "about:blank"
            old = self.url
            if self.window:
                prop = self.window.window.get_full_property(
                    self.window.atom("_SURF_URI"), X.AnyPropertyType
                )
                if prop:
                    old = prop.value.decode("utf8", "replace")
            self.url = uri
            if heavy(old) and not heavy(uri):
                # Reclaim WebKit's page cache on explicit exit from a heavy app.
                self.close()
                self.last_attempt = 0
            elif self.window:
                self.window.navigate(uri)
            elif self.child and old != uri:
                self.close()
                self.last_attempt = 0

    return Pane()
