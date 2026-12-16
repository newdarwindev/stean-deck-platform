"""Read-only comparison of managed image files and a running guest.

The single optional migration only archives four superseded source revisions.
No other path, including an unknown revision of those files, may be moved.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import tarfile
import tempfile
import stat
import sys

APP = Path("/opt/stean")
FONTS = Path("/usr/local/share/fonts/stean")
BACKUP = Path("/var/backups/stean-retired")
# Last deployed Git blobs from f4a2a7a, 3f71f2f and 226d121 respectively.
RETIRED = {
    "modules/monitoring/right/kpi_chart.py": "bdd013f9db231afdaed482e7b2183338c81cf456308145660b62e8bec1d78136",
    "modules/monitoring/right/kpi_render.py": "12cd8c32ed5cb70cc7473310135007a70480f110f06dd070b6adcd3c9f5ba2fa",
    "modules/monitoring/right/panel.py": "afa348a759c2b08cb1bad336b86f5ae84c022da64e442c4c2afce9cae38f7d1d",
    "platform/arcade.py": "ffb6a77122b145f6ad6625e03438c77b5f697a95888d5cd71c571c5ec0dfbb21",
}


def stamp(path):
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError(f"Not a regular file at {path}")
    return [hashlib.sha256(path.read_bytes()).hexdigest(), stat.S_IMODE(meta.st_mode)]


def managed_files(app):
    for name in ("modules", "platform", "profiles", "guide", "packaged"):
        base = app / name
        if base.is_symlink():
            raise ValueError(f"Unexpected link at {base}")
        for root, dirs, files in os.walk(base):
            current = Path(root)
            for d in dirs[:]:
                if d == "__pycache__" or (
                    current == app / "packaged"
                    and (d == "mixer" or re.fullmatch("audio-[0-9a-f]{24}", d))
                ):
                    dirs.remove(d)
                elif (current / d).is_symlink():
                    raise ValueError(f"Unexpected link in {current}")
            for f in files:
                yield (current / f).relative_to(app).as_posix()


def compare(base, expected, found, archive=None, owner=0):
    unknown = found - expected.keys()
    for name in sorted(found | expected.keys()):
        path = base / name
        if not path.is_file() or path.lstat().st_uid != owner:
            raise ValueError(f"Missing file or unexpected owner at {path}")
        row = stamp(path)
        if name in unknown:
            if not archive or row != [RETIRED.get(name), 0o644]:
                raise ValueError(
                    f"Unexpected file at {path}. Review it before continuing."
                )
        elif row != expected[name]:
            raise ValueError(f"Image bytes or mode differ at {path}")
    # Preflight *all* files before archiving any superseded source.
    if unknown:
        archive.mkdir(mode=0o700, parents=True, exist_ok=True)
        if (
            archive.is_symlink()
            or archive.stat().st_uid != owner
            or archive.stat().st_mode & 0o077
        ):
            raise ValueError("Unsafe rollback directory")
        for name in sorted(unknown):
            dest = archive / (RETIRED[name] + "-" + Path(name).name)
            if dest.exists() or dest.is_symlink():
                raise ValueError("Existing rollback copy preserved")
            (base / name).rename(dest)
    return len(unknown)


def legacy_directory(path, base, meta):
    # The original tar-based factory preserved the build account and either
    # 0755 or 0775 on source directories. Only adopt ancestors of verified
    # source members, and require an enrollment marker or retained rollback.
    mode = stat.S_IMODE(meta.st_mode)
    return (
        base == APP
        and path != base
        and path.relative_to(base).parts[0] in ("modules", "platform", "profiles")
        and stat.S_ISDIR(meta.st_mode)
        and (meta.st_uid, meta.st_gid) == (1000, 1000)
        and mode in (0o755, 0o775)
        and (
            (base / ".persistent-workstation").is_file()
            or BACKUP.with_name("stean-original.tgz").is_file()
        )
    )


def legacy_file(path, base, meta):
    """Adopt a packaged source file only when the original tree is retained."""
    mode = stat.S_IMODE(meta.st_mode)
    return (
        base == APP
        and path.relative_to(base).parts[0] in ("modules", "platform", "profiles")
        and stat.S_ISREG(meta.st_mode)
        and (meta.st_uid, meta.st_gid) == (1000, 1000)
        and meta.st_nlink == 1
        and mode in (0o644, 0o755)
        and (
            (base / ".persistent-workstation").is_file()
            or BACKUP.with_name("stean-original.tgz").is_file()
        )
    )


def check_parent(path, base, owner, migrate=False):
    if not path.exists() and not path.is_symlink():
        return
    meta = path.lstat()
    if migrate and legacy_directory(path, base, meta):
        # Change the exact inode without following a link or walking user files.
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if os.fstat(fd).st_ino != meta.st_ino:
                raise ValueError("Image directory changed during migration")
            os.fchown(fd, 0, 0)
            os.fchmod(fd, 0o755)
            meta = os.fstat(fd)
        finally:
            os.close(fd)
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != owner or meta.st_mode & 0o022:
        raise ValueError(f"Unmanaged image directory at {path}")


def install(stream, digest, base, owner=0):
    """Stage a checksum-pinned archive and publish only changed regular files."""
    if base.is_symlink():
        raise ValueError("Unsafe image root")
    base.mkdir(mode=0o755, exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        folder = Path(tmp)
        bundle = folder / ".layer"
        with bundle.open("wb") as output:
            shutil.copyfileobj(stream, output)
        if stamp(bundle)[0] != digest:
            raise ValueError("Incomplete guest image transfer")
        changes = {}
        parents = set()
        with tarfile.open(bundle, "r:gz") as archive:
            for entry in archive:
                item = Path(entry.name)
                if (
                    not entry.isfile()
                    or entry.mode not in (0o755, 0o644)
                    or not item.parts
                    or item.is_absolute()
                    or ".." in item.parts
                    or item.as_posix() != entry.name
                    or entry.name == bundle.name
                ):
                    raise ValueError("Unexpected member in guest image")
                source = folder / item
                target = base / item
                for part in reversed(item.parents):
                    directory = base / part
                    if directory not in parents:
                        check_parent(directory, base, owner, migrate=True)
                        parents.add(directory)
                if target.is_symlink():
                    raise ValueError(f"Unmanaged image destination at {target}")
                if target.exists():
                    meta = target.lstat()
                    if meta.st_uid != owner:
                        if not legacy_file(target, base, meta):
                            raise ValueError(
                                f"Unmanaged image destination at {target}"
                            )
                        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW)
                        try:
                            opened = os.fstat(fd)
                            if opened.st_ino != meta.st_ino:
                                raise ValueError(
                                    "Image destination changed during migration"
                                )
                            os.fchown(fd, owner, owner)
                        finally:
                            os.close(fd)
                source.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(entry) as content, source.open("xb") as out:
                    shutil.copyfileobj(content, out)
                source.chmod(entry.mode)
                if not target.exists() or stamp(target) != stamp(source):
                    changes[source] = target
        for source, target in changes.items():
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            source.replace(target)
    return len(changes)


def main(role, action, digest=None):
    if (
        os.getuid() != 0
        or socket.gethostname().split(".")[0] != role
        or role not in {"left", "right", "viewer", "kiosk"}
        or action not in {"--check", "--install", "--app", "--fonts"}
    ):
        raise ValueError("Run the image verifier on a managed guest")
    if action in ("--app", "--fonts"):
        os.umask(0o022)
        print(install(sys.stdin.buffer, digest, APP if action == "--app" else FONTS))
        return
    if not (APP / ".persistent-workstation").is_file():
        raise ValueError("Guest is not enrolled")
    data = json.load(sys.stdin)
    found = set(managed_files(APP))
    for folder in {parent for name in found for parent in Path(name).parents}:
        check_parent(APP / folder, APP, 0)
    retired = compare(
        APP, data["app"], found, BACKUP if action == "--install" else None
    )
    compare(
        FONTS, data["fonts"], {p.name for p in FONTS.iterdir() if p.name != ".version"}
    )
    if role != "kiosk":
        catalog = json.loads((APP / "guide/fixtures.json").read_bytes())
        if catalog["controller"]["target"] != data["edition"]:
            raise ValueError(f"Incorrect controller guide on {role}")
    print(
        json.dumps(
            {"app": len(data["app"]), "fonts": len(data["fonts"]), "archived": retired}
        )
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
