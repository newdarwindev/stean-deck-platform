"""Install the separate Bazzite Conky panel, preserving the original dashboard."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile
import time

FILES = ("metrics.py", "controls.py", "controls.lua", "companion.conf")
UNIT = "stean-bazzite-conky.service"


def replace(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    os.replace(f.name, path)


def install(config, units, check=False, source=Path(__file__).parent):
    if not (config / "conky.conf").is_file():
        raise ValueError("The existing Bazzite dashboard was not found")
    target = config / "stean-bazzite-host"
    unit = units / UNIT
    if any(p.is_symlink() for p in (config, units, target, unit)):
        raise ValueError("Refusing an unexpected symlink")
    if check:
        return None
    backup = config / f"stean-bazzite-backup-{time.time_ns()}"
    backup.mkdir(mode=0o700)
    if target.exists():
        shutil.copytree(target, backup / target.name)
    if unit.exists():
        shutil.copy2(unit, backup / UNIT)
    target.mkdir(mode=0o700, exist_ok=True)
    units.mkdir(mode=0o700, exist_ok=True)
    for name in FILES:
        replace(target / name, (source / name).read_bytes())
    replace(unit, (source / UNIT).read_bytes())
    return backup


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config-dir", type=Path, default=Path.home() / ".config/conky")
    p.add_argument("--unit-dir", type=Path, default=Path.home() / ".config/systemd/user")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    backup = install(args.config_dir, args.unit_dir, args.check)
    print(f"Backup: {backup}" if backup else "Host dashboard and safe install paths verified")


if __name__ == "__main__":
    main()
