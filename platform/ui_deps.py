"""Add verified bindings and fonts to retained desktops without guest Internet access."""

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from payload import write_payload

PINS = Path(__file__).with_name("ubuntu-ui.json")
ORIGIN = "https://archive.ubuntu.com/ubuntu/"


def packages(role):
    if role in {"left", "right"}:
        return json.loads(PINS.with_name("kali-ui.json").read_text())
    if role not in {"viewer", "kiosk"}:
        raise ValueError("Unknown desktop role")
    if role == "viewer":
        return (
            json.loads(PINS.read_text())
            + json.loads(PINS.with_name("ubuntu-input.json").read_text())
            + json.loads(PINS.with_name("ubuntu-presentation.json").read_text())
        )
    return [
        row
        for row in json.loads(PINS.read_text())
        if row["package"] != "gir1.2-vte-2.91"
    ]


def missing(pins, installed):
    result = []
    for row in pins:
        name = row["package"]
        if name not in installed:
            result.append(row)
        elif installed[name] != row["version"]:
            raise ValueError(
                f"Review the installed version of {name}. Refusing to replace it."
            )
    return result


def cached(row, directory):
    path = directory / Path(row["filename"]).name
    if not path.exists():
        pending = path.with_suffix(".part")
        subprocess.run(
            [
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--retry",
                "3",
                "--max-time",
                "60",
                "--proto",
                "=https",
                row.get("url")
                or (
                    "https://deb.debian.org/debian/"
                    if row["package"].startswith("fonts-")
                    else ORIGIN
                )
                + row["filename"],
                "-o",
                str(pending),
            ],
            check=True,
        )
        if hashlib.sha256(pending.read_bytes()).hexdigest() != row["sha256"]:
            raise RuntimeError("Invalid UI package digest for " + row["package"])
        pending.replace(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise RuntimeError("Invalid UI package in cache: " + row["package"])
    return path


def probe_command(role):
    probe = "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk"
    if role != "kiosk":
        probe += "; gi.require_version('Vte', '2.91'); from gi.repository import Vte"
    kali = role in ("left", "right")
    if role == "viewer":
        probe += "; gi.require_foreign('cairo'); gi.require_version('Poppler', '0.18'); from gi.repository import Poppler; from Xlib.ext import shape"
    if kali:
        probe += "; gi.require_foreign('cairo')"
    check = f'python3 -c "{probe}"'
    if role == "viewer":
        check += " && test -s /usr/lib/xorg/modules/input/libinput_drv.so && test -x /usr/bin/xinput"
    if kali:
        check += " && dpkg-query -W -f='${db:Status-Status}\\n' fonts-lato fonts-liberation fonts-firacode fonts-cantarell | grep -cx installed | grep -qx 4"
    return check


def install(role, remote, cache):
    check = probe_command(role)
    kali = role in ("left", "right")
    if remote(role, f"({check}) 2>/dev/null && echo available || true") == "available":
        return
    if remote(
        role,
        ". /etc/os-release; echo $ID-$VERSION_CODENAME; dpkg --print-architecture",
    ) != ("kali-kali-rolling\namd64" if kali else "ubuntu-noble\namd64"):
        raise RuntimeError(f"Unsupported desktop dependency set for {role}")
    inventory = remote(
        role,
        r"""dpkg-query -W -f='${Package} ${Version} ${db:Status-Status}\n' | awk '$3=="installed"{print $1,$2}'""",
    )
    installed = dict(line.split() for line in inventory.splitlines())
    if kali and installed.get("python3-gi") != packages(role)[0]["version"]:
        raise ValueError(
            "The approved Cairo binding requires the matching PyGObject version"
        )
    cache = cache / ("kali-ui" if kali else "ubuntu-ui")
    required = missing(packages(role), installed)
    cache.mkdir(exist_ok=True, mode=0o700)
    files = {f"{row['package']}.deb": cached(row, cache) for row in required}
    if files:
        sums = "".join(f"{row['sha256']}  {row['package']}.deb\n" for row in required)
        with tempfile.TemporaryFile() as bundle:
            write_payload(bundle, files)
            bundle.seek(0)
            remote(
                role,
                f"""umask 077
d=$(mktemp -d)
trap 'rm -rf -- "$d"' EXIT
cd "$d"
tar xzf -
sha256sum --check --strict --quiet <<'PINS'
{sums}PINS
sudo env DEBIAN_FRONTEND=noninteractive dpkg -i --refuse-downgrade ./*.deb""",
                stream=bundle,
            )
    remote(role, check)
