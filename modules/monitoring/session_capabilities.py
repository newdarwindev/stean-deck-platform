"""Check for the optional desktop accessibility bus before GTK initialization."""

import os
from pathlib import Path


def prepare_gtk(env=os.environ):
    # Some minimal images ship libatspi but no D-Bus activator. Only skip the
    # unavailable bridge. An explicit user choice or a packaged bus wins.
    if env.get("AT_SPI_BUS_ADDRESS") or "NO_AT_BRIDGE" in env:
        return
    roots = [
        env.get("XDG_DATA_HOME") or Path.home() / ".local/share",
        *(env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"),
    ]
    if "XDG_RUNTIME_DIR" in env:
        roots.append(env["XDG_RUNTIME_DIR"])
    if not any(
        (Path(root) / "dbus-1/services/org.a11y.Bus.service").exists()
        for root in roots
        if root
    ):
        env["NO_AT_BRIDGE"] = "1"
