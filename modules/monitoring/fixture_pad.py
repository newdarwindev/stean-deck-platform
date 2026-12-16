"""Install a pinned lookup skill without changing the existing CLI registrations."""

import json
import os
from pathlib import Path
import runpy
import socket
import sys

import statusline

NAME = "codex-fixture-pad"
PLUGIN = NAME + "@" + NAME
ROOT = statusline.ROOT
MARKET = ROOT / "packaged" / NAME


def verify(package, existing, version):
    entry = package.get(PLUGIN, {})
    if not (
        entry.get("installed")
        and entry.get("enabled")
        and entry.get("version") == version
        and entry.get("source", {}).get("path") == str(MARKET)
        and all(package.get(key) == existing[key] for key in existing)
    ):
        raise ValueError("Codex plugin version, source or registration changed")


def main(install):
    import tomllib

    home = Path.home()
    if (
        home != Path("/home/operator")
        or not (ROOT / ".persistent-workstation").exists()
        or socket.gethostname().split(".")[0] not in {"left", "right"}
    ):
        sys.exit("Run on a managed Stean Codex guest")
    os.chdir(home)
    os.umask(0o077)
    os.environ["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    spec = json.loads((ROOT / "platform/ui-sources.json").read_bytes())[NAME]
    version = spec["release"]["tag"][1:]
    statusline.check_files(MARKET, spec["files"])
    statusline.private(statusline.CONFIG)
    before = statusline.plugins()
    if install and PLUGIN not in before:
        config = tomllib.loads(statusline.CONFIG.read_text())
        marketplace = config.get("marketplaces", {}).get(NAME)
        if marketplace is None:
            statusline.codex("plugin", "marketplace", "add", str(MARKET))
        elif marketplace.get("source") != str(MARKET):
            raise ValueError("Another marketplace uses this name")
        statusline.codex("plugin", "add", PLUGIN)
    verify(statusline.plugins(), before, version)
    cache = home / ".codex/plugins/cache" / NAME / NAME / version
    statusline.check_files(cache, spec["files"])
    statusline.private(statusline.CONFIG)
    reader = runpy.run_path(str(cache / "skills/fixture-pad/scripts/pad.py"))
    catalog = reader["load"](ROOT / "guide/fixtures.json")
    for seq, cmd in catalog["bindings"].items():
        if reader["lookup"](catalog, seq)["prompt"] != cmd:
            raise ValueError("Published map mismatch")
    if reader["lookup"](catalog, "ZA")["prompt"] != "..":
        raise ValueError("No fixture directory on Z A")
    print(
        f"Codex Fixture Pad {version} enabled. Verified {len(catalog['bindings'])} sequences."
    )


if __name__ == "__main__":
    main(sys.argv[1:] == ["--install"])
