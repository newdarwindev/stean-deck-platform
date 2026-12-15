#!/usr/bin/python3
"""Launch the enrolled Codex CLI in the lab or through the viewer's private SSH."""

import hashlib
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path("/usr/local/bin")
BINARY = Path("/usr/local/libexec/stean/codex")
# Extracted member of the verified desktop-tools.json Codex 0.171.0 archive.
CODEX_SHA256 = "b76a027d6b210f9a8da7aaf321dd235c700f0ef7a794d4a5314b9af6c134f0f0"
TARGETS = {"left", "right"}


def verified(path):
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        digest = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest() == CODEX_SHA256


def install(
    role, path=TOOLS / "codex", binary=BINARY, launcher=Path(__file__).resolve()
):
    linked = path.is_symlink() and path.readlink() == launcher
    if role in TARGETS:
        if not linked and not verified(path):
            raise ValueError("Refusing to replace an unknown Codex installation")
        if not binary.exists() and not linked:
            # Preserve the original executable and all running processes.
            binary.parent.mkdir(parents=True, mode=0o755, exist_ok=True)
            os.link(path, binary)
        if not verified(binary):
            raise ValueError("Expected the pinned Stean CLI binary")
    elif role != "viewer" or (not linked and (path.exists() or path.is_symlink())):
        raise ValueError("This installation already has a different launcher")
    if not linked:
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            link = Path(temp) / "codex"
            link.symlink_to(launcher)
            link.replace(path)


def selected():
    try:
        name = subprocess.check_output(
            [
                "tmux",
                "-N",
                "display-message",
                "-p",
                "-t",
                "remote-ssh:Hosts",
                "#{@remote_target}",
            ],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "left"
    return name if name in TARGETS else "left"


def viewer(args, tty):
    target = selected()
    if args and args[0] in ("--left", "--right"):
        target = args[0][2:]
        args = args[1:]
    # Pass only CLI arguments. The receiving shell must not reparse them.
    return [
        "/usr/bin/ssh",
        "-t" if tty else "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ConnectTimeout=7",
        "rdp-" + target,
        shlex.join(["/usr/local/bin/codex", *args]),
    ]


def tracing(args, host, home, env):
    # Administrative commands, especially plugin installation, can run before
    # enrollment. Never change options passed explicitly by the simulator.
    if (
        args[:1] == ["--no-daemon"]
        or any(arg in {"--version", "-V", "--help", "-h"} for arg in args)
        or (args and args[0] in {"plugin", "mcp", "login", "logout", "app-server"})
        or home != Path("/home/operator")
        or host not in TARGETS
    ):
        return [], env
    sys.path.insert(0, str(ROOT / "modules/telemetry"))
    import mock_tracing

    if not mock_tracing.enrolled(home, env):
        return [], env
    options = [part for value in mock_tracing.overrides(host) for part in ("-c", value)]
    return options, mock_tracing.trace_env(host, os.getcwd(), env)


def target(args, trace=()):
    # The simulation runner and the plugin installer already pass their own
    # explicitly pinned options. Never override their hook or tracing settings.
    if args[:1] == ["--no-daemon"]:
        return [str(BINARY), *args]
    return [
        str(BINARY),
        "--no-daemon",
        "-c",
        'model="gpt-5.5"',
        # This offline endpoint implements exactly the recorded gpt-5.5 model.
        # Use the CLI's "Use existing model" selection for this process only.
        "-c",
        'notice.model_migrations={"gpt-5.5"="gpt-6-sol"}',
        "-c",
        'model_provider="stean_fixture"',
        "-c",
        'model_providers.stean_fixture={name="Stean fixture",base_url="http://127.0.0.1:17601/v1",wire_api="responses",request_max_retries=0,stream_max_retries=0}',
        "-c",
        # Xfce, tmux and the private TLS endpoint use local sockets. Limit
        # writes to the work area and keep interactive approvals enabled.
        'sandbox_mode="workspace-write"',
        "-c",
        "sandbox_workspace_write.network_access=true",
        "-c",
        'approval_policy="on-request"',
        "-c",
        "check_for_update_on_startup=false",
        "-c",
        "analytics.enabled=false",
        "-c",
        "feedback.enabled=false",
        *(trace or ["--disable", "hooks"]),
        *args,
    ]


def main(args):
    role = socket.gethostname().split(".")[0]
    if not (ROOT / ".persistent-workstation").exists() or role not in TARGETS | {
        "viewer"
    }:
        sys.exit("Only an enrolled Stean desktop may start this launcher")
    if args == ["--install-stean-launcher"] and os.geteuid() == 0:
        os.umask(0o022)
        install(role)
        return
    tty = sys.stdin.isatty() and sys.stdout.isatty()
    env = os.environ
    if role == "viewer":
        command = viewer(args, tty)
        if tty:
            print(
                "Stean Deck  ·  " + command[-2][4:].upper() + " via private SSH",
                flush=True,
            )
    else:
        options, env = tracing(args, role, Path.home(), env)
        command = target(args, options)
        if tty and not args:
            print(
                f"Stean {role.upper()}  ·  Isolated Codex fixtures. Try hi or .. for the directory",
                flush=True,
            )
    os.execve(command[0], command, env)


if __name__ == "__main__":
    main(sys.argv[1:])
