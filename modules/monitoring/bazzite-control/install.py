"""Install only the user-local left physical GTK Control Center and its service."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile
import time

FILES = ("panel.lua", "panel.conf", "panel.py", "control_ui.py")
UNIT = "stean-bazzite-control.service"


def replace(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    os.replace(f.name, path)


def install(config, units, check=False, source=Path(__file__).parent):
    target, unit = config / "stean-bazzite-control", units / UNIT
    if not (config / "conky.conf").is_file() or any(p.is_symlink() for p in (config, units, target, unit)):
        raise ValueError("Existing Bazzite Conky configuration not safely recognized")
    if check:
        return None
    backup = config / f"stean-bazzite-control-backup-{time.time_ns()}"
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
    a = p.parse_args()
    result = install(a.config_dir, a.unit_dir, a.check)
    print(f"Control Center backup: {result}" if result else "Control Center install paths verified")


if __name__ == "__main__":
    main()
