"""Use the pinned Strix Observe layout with an allowlist of guest-local readers."""

from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules/desktop/viewer"))
from tones import ACCENT

SOURCE = ROOT / "packaged/strix-observe"
HERE = Path(__file__).resolve().parent
VIEW = "/opt/stean/modules/monitoring/right/observer.py"
KUBE = "/home/operator/.kube/config"
SESSION = "observe"
SHAPE = {"Overview": 5, "K9s": 1, "Docker": 1, "Host": 1, "Storage": 3, "Logs": 2}
# Includes both branches that create Overview in the installed source file.
READERS = (
    "cluster",
    "cluster",
    "docker",
    "system",
    "podman",
    "user",
    "K9s",
    "Docker",
    "Host",
    "filesystem",
    "pool",
    "io",
    "system-log",
    "user-log",
)
NATIVE = {
    "K9s": f"/usr/local/bin/k9s --kubeconfig {KUBE} --context local --all-namespaces --command pods --readonly --splashless --request-timeout 5s --refresh 5",
    "Docker": "/usr/local/bin/lazydocker",
    "Host": "/usr/bin/btop --update 2500",
}


def source(name):
    data = (SOURCE / name).read_bytes()
    pins = json.loads((ROOT / "platform/ui-sources.json").read_text())["strix-observe"][
        "files"
    ]
    if hashlib.sha256(data).hexdigest() != pins[name]:
        raise ValueError("Strix Observe source has changed")
    return data.decode()


def adapt(text, session=SESSION):
    if session not in (SESSION, "observe-stage"):
        raise ValueError("Unsupported tmux name")
    output = []
    index = 0
    for line in text.splitlines():
        if line.strip().startswith("#"):
            continue
        if line.lstrip().startswith(("new-session ", "new-window ", "split-window ")):
            prefix = re.match(
                r"^(\s*(?:new-session|new-window|split-window)\s+[-a-zA-Z0-9 .:=%]+?) [/'\"]",
                line,
            )
            if not prefix or index >= len(READERS):
                raise ValueError("Unreviewed Observe command")
            key = READERS[index]
            command = NATIVE.get(key, f"/usr/bin/python3 {VIEW} {key}")
            line = prefix[1] + " " + command
            index += 1
        line = line.replace("strix-observe", session)
        line = line.replace("NVME / DISK I/O", "GUEST DISK I/O").replace(
            "LVM THIN POOL / LATEST CAPACITY SAMPLE", "STRIX / FILESYSTEM AND THIN POOL"
        )
        line = line.replace("DOCKER CONTAINERS", "DOCKER / NESTED JOBS").replace(
            "ROOTLESS PODMAN CONTAINERS", "ROOTLESS PODMAN / STRIX"
        )
        line = line.replace("USER SERVICES", "USER SERVICES / FIXTURE")
        output.append(line)
    result = "\n".join(output) + "\n"
    if index != len(READERS) or "/home/standard" in result or "runspindle-" in result:
        raise ValueError("Incomplete guest command mapping")
    return result


def launcher():
    text = source(".local/bin/strix-observe")
    words = shlex.split(text, comments=True)
    if words != [
        "exec",
        "/usr/bin/tmux",
        "start-server",
        ";",
        "source-file",
        "$HOME/.config/strix-observe/tmux.conf",
        ";",
        "attach-session",
        "-t",
        "=strix-observe",
    ]:
        raise ValueError("Unknown Strix Observe launcher")
    return [*words[2:5], "-"], [*words[7:9], "=observe"]


def tmux(*args, payload=None):
    return subprocess.check_output(
        ["/usr/bin/tmux", "-u", *args], input=payload, text=True, timeout=12
    ).strip()


def exists(name):
    return not subprocess.run(
        ["/usr/bin/tmux", "has-session", "-t", "=" + name], stderr=subprocess.DEVNULL
    ).returncode


def panes(name):
    lines = tmux(
        "list-panes",
        "-s",
        "-t",
        "=" + name,
        "-F",
        "#{window_name}|#{pane_id}|#{pane_current_command}|#{pane_start_command}",
    )
    return [line.split("|", 3) for line in lines.splitlines()]


def legacy(rows, version, attached):
    """Only migrate the known, detached seven passive panels. Never close shells."""
    expected = {
        ("Overview", "python3", f"exec python3 {VIEW} cluster"),
        ("Overview", "python3", f"exec python3 {VIEW} runtime"),
        ("Storage", "python3", f"exec python3 {VIEW} storage"),
        ("Logs", "python3", f"exec python3 {VIEW} logs"),
        (
            "K9s",
            "k9s",
            f"exec k9s --kubeconfig {KUBE} --context local --readonly -A --request-timeout 5s --refresh 5",
        ),
        ("Docker", "lazydocker", "exec lazydocker"),
        ("Host", "btop", "exec btop"),
    }
    actual = {(name, program, cmd.strip('"')) for name, _, program, cmd in rows}
    return (
        len(rows) == 7
        and actual == expected
        and bool(re.fullmatch("[0-9a-f]{64}", version))
        and attached == "0"
    )


def shape(name):
    return dict(Counter(p[0] for p in panes(name)))


def load(name, settings):
    launch, _ = launcher()
    tmux(*launch, payload=adapt(settings, name))
    if shape(name) != SHAPE:
        raise ValueError("Unexpected Strix Observe pane arrangement")


def migrate(settings):
    def ready():
        return legacy(
            panes(SESSION),
            tmux("show-options", "-qv", "-t", SESSION, "@stean_observer_version"),
            tmux("display-message", "-p", "-t", SESSION + ":", "#{session_attached}"),
        )

    if exists("observe-stage") or exists("observe-old") or not ready():
        raise RuntimeError(
            "Unexpected or attached observer session. Leaving all panes intact."
        )
    load("observe-stage", settings)
    if not ready():
        raise RuntimeError("Observer changed during migration")
    tmux(
        "rename-session",
        "-t",
        "=observe",
        "observe-old",
        ";",
        "rename-session",
        "-t",
        "=observe-stage",
        SESSION,
    )
    tmux("kill-session", "-t", "=observe-old")


def prepare():
    settings = source(".config/strix-observe/tmux.conf")
    if exists(SESSION) and not tmux(
        "show-options", "-qv", "-t", SESSION, "@stean_strix_config"
    ):
        migrate(settings)
    else:
        load(SESSION, settings)
    version = hashlib.sha256(
        settings.encode()
        + (HERE / "observer.py").read_bytes()
        + (HERE.parent / "terminal_view.py").read_bytes()
    ).hexdigest()
    old = tmux("show-options", "-qv", "-t", SESSION, "@stean_strix_config")
    for name, pane, program, cmd in panes(SESSION):
        if old and version != old and program == "python3" and VIEW in cmd:
            tmux("respawn-pane", "-k", "-t", pane)
        if (
            not program
            and tmux("display-message", "-p", "-t", pane, "#{pane_dead}") == "1"
        ):
            tmux("respawn-pane", "-t", pane)
    subprocess.run(
        ["bash", str(HERE.parent / "tmux-style.sh"), SESSION, "STRIX"], check=True
    )
    tmux(
        "set",
        "-t",
        SESSION,
        "@stean_strix_config",
        version,
        ";",
        "set",
        "-t",
        SESSION,
        "status-right",
        "#{?#{e|>=:#{client_width},100},#[fg=#a4bbd6]C-b w tabs · z zoom    ,}#[fg=#86dfc9]%H:%M UTC ",
    )
    if not old:
        tmux("select-window", "-t", "observe:Overview")
    for name in ("Overview", "Storage", "Logs"):
        tmux(
            "set",
            "-w",
            "-t",
            SESSION + ":" + name,
            "pane-border-format",
            " #[fg=" + ACCENT["right"] + ",bold]#{pane_title}#[default] ",
        )


if __name__ == "__main__":
    os.umask(0o077)
    with (Path(os.environ["XDG_RUNTIME_DIR"]) / "stean-observe.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        prepare()
    _, attach = launcher()
    os.execv("/usr/bin/tmux", ["tmux", "-u", *attach])
