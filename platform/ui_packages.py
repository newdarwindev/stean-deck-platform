"""Stage exact upstream UI files on the controller, then verify again inside each image.

Private GitHub access stays on the Mac. Never install a checkout's .git directory,
user settings, display credentials, cached dashboards or live observations.
"""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

from payload import write_payload

ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).with_name("ui-sources.json")
PREFIX = "packaged"
MAX_FILE = 8 * 1024 * 1024
SOURCE_PATHS = {
    "strix-observe": {
        ".local/bin/monitoring-terminal-layout",
        ".local/bin/strix-observe-open",
        ".local/bin/strix-observe",
        ".config/strix-observe/tmux.conf",
    },
    "codex-agents": {".local/bin/codex-agents-desktop"},
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(data, checksum, name):
    if not data or len(data) > MAX_FILE or digest(data) != checksum:
        raise ValueError(f"Review the changed UI dependency {name}")
    return data


def relative(value):
    parts = value.split("/")
    if not all(
        re.fullmatch(r"[.a-zA-Z0-9_-]+", part) and part not in {".", ".."}
        for part in parts
    ):
        raise ValueError("Only explicit relative UI source paths are allowed")
    return value


def manifest():
    entries = json.loads(LOCK.read_text())
    for name, spec in entries.items():
        relative(name)
        if "/" in name or not set(spec["roles"]) <= {
            "viewer",
            "left",
            "right",
            "kiosk",
        }:
            raise ValueError("Invalid package or deployment role")
        if spec.get("installed"):
            if set(spec["files"]) != SOURCE_PATHS.get(name):
                raise ValueError(
                    "Only the reviewed Strix UI files may be packaged locally"
                )
        else:
            if not re.fullmatch(
                r"newdarwindev/[a-z0-9-]+", spec["repository"]
            ) or not re.fullmatch(r"[0-9a-f]{40}", spec["commit"]):
                raise ValueError(
                    "UI dependencies must be pinned to their reviewed Git commits"
                )
            if spec["root"]:
                relative(spec["root"].rstrip("/"))
        if "release" in spec:
            release = spec["release"]
            if (
                spec.get("installed")
                or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", release["tag"])
                or release["file"] != name + "-plugin.tar.gz"
                or not re.fullmatch("[0-9a-f]{64}", release["sha256"])
                or spec["root"] != name + "/"
            ):
                raise ValueError("Invalid pinned release")
        for path, checksum in spec["files"].items():
            relative(path)
            if not re.fullmatch("[0-9a-f]{64}", checksum):
                raise ValueError("Incomplete UI dependency hash")
    return entries


def files_for(role=None, installed=False):
    return {
        f"{PREFIX}/{name}/{file}": pin
        for name, spec in manifest().items()
        if (not role or role in spec["roles"])
        and bool(spec.get("installed")) == installed
        for file, pin in spec["files"].items()
    }


def checkout(spec, directory):
    """Use git objects only, including when a local working copy has pending changes."""
    repo = spec["repository"]
    revision = spec["commit"]
    name = repo.split("/")[1]
    candidates = [
        Path(
            os.environ.get(
                "SDP_UI_CHECKOUTS", Path.home() / "repos/github/newdarwindev"
            )
        )
        / name,
        directory / name,
    ]
    for path in candidates:
        if (
            path.is_dir()
            and not subprocess.run(
                ["git", "-C", path, "cat-file", "-e", revision + "^{commit}"],
                stderr=subprocess.DEVNULL,
            ).returncode
        ):
            return path
    path = candidates[-1]
    if not path.exists():
        subprocess.run(["git", "init", "--quiet", "--bare", path], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            path,
            "fetch",
            "--quiet",
            "--depth=1",
            "--no-tags",
            f"https://github.com/{repo}.git",
            revision,
        ],
        check=True,
    )
    return path


def released_files(spec, directory):
    """Ship the upstream marketplace archive. Check both archive and file pins."""
    pin = spec["release"]
    archive = directory / (pin["sha256"] + ".tar.gz")
    if not archive.exists():
        url = f"https://github.com/{spec['repository']}/releases/download/{pin['tag']}/{pin['file']}"
        data = subprocess.check_output(
            [
                "curl",
                "--proto",
                "=https",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--retry",
                "2",
                "--max-time",
                "90",
                "--max-filesize",
                str(MAX_FILE),
                url,
            ],
            timeout=300,
        )
        store_file(archive, checked(data, pin["sha256"], pin["file"]))
    checked(archive.read_bytes(), pin["sha256"], pin["file"])
    paths = {spec["root"] + f: f for f in spec["files"]}
    result = {}
    with tarfile.open(archive, "r:gz") as source:
        for member in source:
            if member.isdir():
                continue
            if (
                not member.isfile()
                or member.name not in paths
                or member.size > MAX_FILE
            ):
                raise ValueError("Unexpected marketplace file")
            file = paths.pop(member.name)
            result[file] = checked(
                source.extractfile(member).read(), spec["files"][file], file
            )
    if paths:
        raise ValueError("Incomplete marketplace package")
    return result


def package(stream, directory, approved=None):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix="stean-ui-") as tmp:
        paths = {}
        if approved is not None:
            paths.update(installed_sources(approved))
        for name, spec in manifest().items():
            if spec.get("installed"):
                continue
            released = released_files(spec, directory) if "release" in spec else None
            if released is None:
                repo = checkout(spec, directory)
            for file, pin in spec["files"].items():
                path = f"{PREFIX}/{name}/{file}"
                source = spec["commit"] + ":" + spec["root"] + file
                data = (
                    released[file]
                    if released is not None
                    else subprocess.check_output(["git", "-C", repo, "show", source])
                )
                target = Path(tmp) / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(checked(data, pin, path))
                paths[path] = target
        write_payload(stream, paths)


def reference_fonts():
    """Read the pinned Lima installer as data. Do not invoke its VM installer."""
    import ast
    import zipfile

    spec = manifest()["lima-remote-desktop-fonts"]
    root = (
        Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        / "stean-deck-platform"
    )
    folder = root / "fonts"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    script = "scripts/install-fonts.py"
    repo = checkout(spec, root / "git")
    data = subprocess.check_output(
        ["git", "-C", repo, "show", spec["commit"] + ":" + script]
    )
    source = ast.parse(checked(data, spec["files"][script], script))
    pin = next(
        node
        for node in source.body
        if isinstance(node, ast.Assign)
        and getattr(node.targets[0], "id", None) == "FONTS"
    )
    fonts = {}
    digests = json.loads(LOCK.with_name("fonts.json").read_text())
    for url, expected, member, name in ast.literal_eval(pin.value):
        file = folder / relative(name)
        if not file.exists():
            with tempfile.TemporaryDirectory(prefix="download-", dir=folder) as tmp:
                path = Path(tmp) / "font.zip"
                subprocess.run(
                    [
                        "curl",
                        "--proto",
                        "=https",
                        "-fsSL",
                        "--max-time",
                        "240",
                        "--retry",
                        "2",
                        url,
                        "-o",
                        path,
                    ],
                    check=True,
                )
                if digest(path.read_bytes()) != expected:
                    raise ValueError("Invalid pin for " + name)
                with zipfile.ZipFile(path) as z:
                    store_file(file, checked(z.read(member), digests[name], name))
        checked(file.read_bytes(), digests[name], name)
        fonts[name] = file
    return fonts


@contextmanager
def bundle(approved=None):
    cache = (
        Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        / "stean-deck-platform/git"
    )
    with tempfile.TemporaryFile() as stream:
        package(stream, cache, approved)
        stream.seek(0)
        yield stream


def store_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise ValueError("Unexpected link in the UI cache")
    if path.is_file() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
    os.replace(f.name, path)


def receive(stream, folder, expected):
    pending = expected.copy()
    with tarfile.open(fileobj=stream, mode="r|gz") as archive:
        for member in archive:
            if (
                not member.isfile()
                or member.name not in pending
                or member.size > MAX_FILE
            ):
                raise ValueError("Unexpected UI package entry")
            data = checked(
                archive.extractfile(member).read(),
                pending.pop(member.name),
                member.name,
            )
            store_file(folder / member.name, data)
    if pending:
        raise ValueError("Incomplete UI package payload")


def cache_root(state):
    return state / "cache" / ("ui-" + digest(LOCK.read_bytes())[:20])


def test_rotation(folder):
    """Exercise the exact installed writer without using any live client logs."""
    import io
    import runpy

    writer = runpy.run_path(
        str(folder / PREFIX / "lima-remote-desktop/bounded-log.py")
    )["write_log"]
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        path = Path(temp) / "test.log"
        writer(io.BytesIO(b"a" * 500 + b"last"), path, 37)
        segments = list(Path(temp).iterdir())
        if (
            len(segments) != 2
            or not path.read_bytes().endswith(b"last")
            or any(p.stat().st_size > 37 or p.stat().st_mode & 0o077 for p in segments)
        ):
            raise ValueError("The packaged log writer did not preserve private bounds")


def installed_sources(folder):
    paths = {}
    for name, pin in files_for(installed=True).items():
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid():
            raise ValueError("Missing reviewed desktop source " + name)
        checked(path.read_bytes(), pin, name)
        paths[name] = path
    return paths


def stage(stream, state, portable=False):
    folder = cache_root(state)
    expected = files_for()
    if portable:
        expected.update(files_for(installed=True))
    receive(stream, folder, expected)
    test_rotation(folder)
    if portable:
        installed_sources(folder)
        return
    for name, spec in manifest().items():
        if not spec.get("installed"):
            continue
        for file, pin in spec["files"].items():
            target = folder / PREFIX / name / file
            path = target if target.is_file() else Path.home() / file
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_uid != os.getuid()
            ):
                raise ValueError("No reviewed local UI source for " + file)
            data = checked(path.read_bytes(), pin, file)
            store_file(target, data)


def for_guest(state, role):
    folder = cache_root(state)
    checked_paths = {}
    for name, pin in {**files_for(role), **files_for(role, installed=True)}.items():
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(
                f"Missing pinned source {name}, use the controller to stage it"
            )
        checked(path.read_bytes(), pin, name)
        checked_paths[name] = path
    return checked_paths


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "modules/hypervisor"))
    from guest import STATE, PROFILE

    os.umask(0o077)
    system = PROFILE.get("host", {}).get("os", "bazzite")
    if sys.argv[1:] == ["--export-installed"] and system == "kali":
        # A portable controller receives the five reviewed files, never HOME.
        write_payload(sys.stdout.buffer, installed_sources(cache_root(STATE)))
    elif sys.argv[1:] == ["--receive"]:
        stage(sys.stdin.buffer, STATE, portable=system == "bazzite")
        print("Verified pinned UI packages for " + ", ".join(PROFILE["roles"]))
    else:
        raise SystemExit("Run make target from the controller")
