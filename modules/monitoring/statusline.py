"""Enroll the official cost statusline package in an isolated operator account."""

import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile

NAME = "custom-estimated-thread-cost"
PLUGIN = NAME + "@" + NAME
ROOT = Path(__file__).resolve().parents[2]
MARKET = ROOT / "packaged" / NAME
TRACING = "tracing@codex-observability-plugin"
PROVIDER = {"server": NAME, "tool": "statusline"}
ITEMS = [
    "model-with-reasoning",
    "current-dir",
    "branch-changes",
    "thread-name",
    "permissions",
    "approval-mode",
    "used-tokens",
    "estimated-thread-cost",
]
HOME = Path.home()
CONFIG = HOME / ".codex/config.toml"
SETTINGS = HOME / ".config/codex-thread-cost/config.json"
CA = Path("/usr/local/share/ca-certificates/stean-ca.crt")
CREDENTIALS = HOME / ".codex/langfuse.json"


def configure(text, settings):
    """Add just the missing keys. Preserve local selections, comments and plugin trust."""
    provider = settings.get("tui", {}).get("status_line_provider")
    if provider and provider != PROVIDER or NAME in settings.get("mcp_servers", {}):
        raise ValueError("Another provider or a duplicate registration exists")
    groups = {
        "features": {"tui_extensions_statusline": (True, "true")},
        "tui": {
            "status_line_provider": (
                PROVIDER,
                '{ server = "' + NAME + '", tool = "statusline" }',
            ),
            "status_line": (None, json.dumps(ITEMS)),
            "status_line_use_colors": (None, "true"),
        },
    }
    for group, options in groups.items():
        existing = settings.get(group, {})
        lines = []
        for key, (expected, value) in options.items():
            if key in existing:
                if expected is not None and existing[key] != expected:
                    raise ValueError("Conflicting statusline setting: " + key)
            else:
                lines.append(f"{key} = {value}\n")
        if lines:
            match = re.search(rf"(?m)^\s*\[{group}\][ \t]*(?:#[^\n]*)?(?:\n|$)", text)
            if not match:
                if group in settings:
                    raise ValueError("Cannot extend inline settings safely")
                text = text.rstrip() + f"\n\n[{group}]\n" + "".join(lines)
            else:
                i = match.end()
                text = text[:i].rstrip("\n") + "\n" + "".join(lines) + text[i:]
    return text


def codex(*args):
    return subprocess.check_output(
        ["/usr/local/bin/codex", "--no-daemon", *args], text=True, timeout=30
    )


def plugins():
    installed = json.loads(codex("plugin", "list", "--json"))["installed"]
    return {item["pluginId"]: item for item in installed}


def check_files(root, files):
    for name, expected in files.items():
        path = root / name
        if (
            path.is_symlink()
            or not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != expected
        ):
            raise ValueError("Incorrect statusline package content: " + name)


def check_registration(info, version):
    if not (
        info
        and info["installed"]
        and info["enabled"]
        and info["version"] == version
        and Path(info["source"]["path"]).resolve() == MARKET
    ):
        raise ValueError("Unexpected statusline plugin configuration")


def private(path):
    st = path.lstat()
    if (
        path.is_symlink()
        or not path.is_file()
        or st.st_uid != os.getuid()
        or st.st_mode & 0o077
    ):
        raise ValueError("Require a private, operator-owned file: " + path.name)


def replace(path, value, original=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write(value)
    try:
        if original is None:
            os.link(f.name, path)
        elif path.read_text() != original:
            raise RuntimeError("Configuration changed during enrollment")
        else:
            os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def verify_provider(version):
    base = HOME / ".codex/plugins/cache" / NAME / NAME / version
    entry = json.loads(codex("mcp", "get", NAME, "--json"))
    transport = entry["transport"]
    if not (
        entry["enabled"]
        and transport["command"] == "python3"
        and transport["args"] == [str(base / "run.py")]
    ):
        raise ValueError("Codex is not using the pinned statusline entrypoint")
    uri = "ui://" + NAME + "/footer"
    calls = [("initialize", {}), ("tools/list", {}), ("resources/read", {"uri": uri})]
    payload = "".join(
        json.dumps(dict(jsonrpc="2.0", id=i, method=method, params=params)) + "\n"
        for i, (method, params) in enumerate(calls, 1)
    )
    raw = subprocess.check_output(
        [transport["command"], "-B", *transport["args"]],
        input=payload,
        text=True,
        timeout=8,
    )
    init, tools, footer = [json.loads(row)["result"] for row in raw.splitlines()]
    if (
        init["serverInfo"] != {"name": NAME, "version": version}
        or [t["name"] for t in tools["tools"]] != ["statusline"]
        or footer["contents"][0]["uri"] != uri
        or not json.loads(footer["contents"][0]["text"])["children"]
    ):
        raise ValueError("Statusline protocol check failed")


def main(install):
    import tomllib

    if (
        HOME != Path("/home/operator")
        or not (ROOT / ".persistent-workstation").exists()
        or socket.gethostname().split(".")[0] not in {"left", "right"}
    ):
        sys.exit("Only an enrolled left or right operator may configure this plugin")
    os.umask(0o077)
    os.chdir(HOME)
    os.environ["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    spec = json.loads((ROOT / "platform/ui-sources.json").read_text())[NAME]
    version = spec["release"]["tag"].removeprefix("v")
    check_files(MARKET, spec["files"])
    private(CONFIG)
    private(CREDENTIALS)
    connection = {
        "base_url": "https://left:8443",
        "credentials_file": str(CREDENTIALS),
        "ca_file": str(CA),
    }
    if (
        not CA.is_file()
        or json.loads(CREDENTIALS.read_bytes()).get("base_url")
        != connection["base_url"]
    ):
        raise ValueError("Missing enrolled project or guest CA")
    if SETTINGS.exists():
        private(SETTINGS)
        if json.loads(SETTINGS.read_bytes()) != connection:
            raise ValueError("Preserve the existing provider configuration")
    elif not install:
        raise FileNotFoundError(SETTINGS)
    before = CONFIG.read_text()
    existing = tomllib.loads(before)
    checked = plugins()
    if not checked.get(TRACING, {}).get("enabled"):
        raise ValueError("Set up the original tracing plugin first")
    tracing = checked[TRACING]
    configure(before, existing)
    if install:
        if PLUGIN not in checked:
            backup = CONFIG.with_name("config.toml.before-stean-statusline")
            if not backup.exists():
                replace(backup, before)
            marketplace = existing.get("marketplaces", {}).get(NAME)
            if not marketplace:
                codex("plugin", "marketplace", "add", str(MARKET))
            elif marketplace.get("source") != str(MARKET):
                raise ValueError("An unrelated marketplace uses this name")
            codex("plugin", "add", PLUGIN)
            checked = plugins()
        check_registration(checked.get(PLUGIN), version)
        if not SETTINGS.exists():
            SETTINGS.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
            replace(SETTINGS, json.dumps(connection, indent=2) + "\n")
        text = CONFIG.read_text()
        updated = configure(text, tomllib.loads(text))
        tomllib.loads(updated)
        if text != updated:
            replace(CONFIG, updated, text)
    check_registration(checked.get(PLUGIN), version)
    check_files(HOME / ".codex/plugins/cache" / NAME / NAME / version, spec["files"])
    private(CONFIG)
    private(SETTINGS)
    settings = tomllib.loads(CONFIG.read_text())
    if (
        settings["tui"]["status_line_provider"] != PROVIDER
        or settings["features"]["tui_extensions_statusline"] is not True
        or plugins()[TRACING] != tracing
    ):
        raise ValueError("Statusline selection or tracing registration changed")
    verify_provider(version)
    print(
        f"Codex statusline {version} enabled. {len(spec['files'])} files and MCP footer verified."
    )


if __name__ == "__main__":
    main(sys.argv[1:] == ["--install"])
