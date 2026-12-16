"""Reproducible application and font layers for each isolated workstation.

Only Git-indexed sources and individually verified dependencies are inputs.
Disks, cloud-init seeds, settings, recordings and runtime data never enter a layer.
"""

import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

from fingerprint import fingerprint
import fixture_guide
import image_guest
from payload import safe_name, write_payload
import ui_packages

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("modules", "platform", "profiles")
FONT_ROOT = Path("/usr/share/fonts/truetype")
PRIVATE_FONT = "/usr/local/share/fonts/stean"


def tracked(root=ROOT):
    paths = (
        subprocess.check_output(["git", "ls-files", "-z", "--", *SOURCES], cwd=root)
        .decode()
        .strip("\0")
        .split("\0")
    )
    if not paths or not paths[0]:
        raise ValueError("Expected the committed workstation sources")
    return [root / safe_name(name) for name in paths]


def fonts(root, state, edition):
    files = {}
    for name, pin in json.loads((root / "platform/fonts.json").read_text()).items():
        path = state / "cache" / name
        if path.exists():
            if image_guest.stamp(path)[0] != pin:
                raise ValueError("Bad font digest " + name)
            files[name] = path
    if (
        not {"OpenMoji-black-glyf.ttf", "SymbolsNerdFontMono-Regular.ttf"}
        <= files.keys()
    ):
        raise ValueError("Stage the pinned Lima fonts from the controller")
    if edition == "strix":
        for name in (
            "dejavu/DejaVuSans.ttf",
            "dejavu/DejaVuSans-Bold.ttf",
            "dejavu/DejaVuSansMono.ttf",
            "dejavu/DejaVuSansMono-Bold.ttf",
            "noto/NotoColorEmoji.ttf",
        ):
            path = FONT_ROOT / name
            if path.exists():
                files[path.name] = path
        if "NotoColorEmoji.ttf" not in files:
            raise ValueError("Install fonts-noto-color-emoji on the host")
    # The portable image installs DejaVu and Noto from its distribution.
    return files


def layer_files(common, docs, ui, role):
    if role not in {"viewer", "left", "right", "kiosk"}:
        raise ValueError("Unknown guest role")
    files = {**common, **ui}
    if role in {"left", "right"}:
        files.update(docs)
    elif role == "viewer":
        files.update({name: docs[name] for name in fixture_guide.VIEWER})
    return files


def inventory(files):
    result = {}
    for name, path in files.items():
        digest, mode = image_guest.stamp(path)
        result[safe_name(name)] = [digest, 0o755 if mode & 0o111 else 0o644]
    return result


def layer(folder, name, files, build):
    # Layer bytes must be independent of checkout order and checkout mtimes.
    dst = folder / (name + ".tar.gz")
    expected = inventory(files)
    if build:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            path = Path(tmp) / dst.name
            with path.open("xb") as out:
                write_payload(out, dict(sorted(files.items())))
            path.chmod(0o600)
            path.replace(dst)
    digest, mode = image_guest.stamp(dst)
    if mode != 0o600 or dst.stat().st_uid != os.getuid():
        raise ValueError("Image cache is not private")
    return {"sha256": digest, "files": expected, "size": dst.stat().st_size}


def edition_for(profile):
    return "strix" if profile.get("host", {}).get("os") == "kali" else "bazzite"


class Images:
    def __init__(self, state, profile, build=False, root=ROOT):
        self.state = state
        self.edition = edition_for(profile)
        self.folder = state / "cache" / "workstation-images"
        if build:
            self.folder.mkdir(mode=0o700, exist_ok=True)
        if (
            self.folder.is_symlink()
            or self.folder.stat().st_uid != os.getuid()
            or self.folder.stat().st_mode & 0o077
        ):
            raise ValueError("Expected a private image directory")
        self.source = fingerprint(root)
        docs = fixture_guide.verified(state / "cache/fixture-guide", self.source)
        guide = json.loads(docs["guide/fixtures.json"].read_bytes())
        if (
            guide["controller"]["target"] != self.edition
            or guide["controller"]["id"] != profile["controller"]
        ):
            raise ValueError("Guide edition differs from the selected profile")
        self.sequences = len(guide["bindings"])
        common = {str(p.relative_to(root)): p for p in tracked(root)}
        self.layers = {
            "fonts": layer(
                self.folder, "fonts", fonts(root, state, self.edition), build
            )
        }
        for role in profile["roles"]:
            ui = ui_packages.for_guest(state, role)
            files = layer_files(common, docs, ui, role)
            self.layers[role] = layer(self.folder, role, files, build)
        if self.source != fingerprint(root):
            raise ValueError("Source changed during the image build")
        self.manifest = {
            "version": 1,
            "sourceSHA256": self.source,
            "edition": self.edition,
            "profile": profile,
            "layers": self.layers,
        }
        path = self.folder / "manifest.json"
        if build:
            with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
                record = Path(tmp) / path.name
                record.write_text(
                    json.dumps(self.manifest, sort_keys=True, indent=2) + "\n"
                )
                record.chmod(0o600)
                record.replace(path)
        if path.is_symlink() or json.loads(path.read_bytes()) != self.manifest:
            raise ValueError(
                "Image cache differs from the committed inputs. Rebuild the layers."
            )
        self.digest = image_guest.stamp(path)[0]

    def describe(self):
        print(f"{self.edition} · {self.sequences} sequences · manifest {self.digest}")
        for name, meta in self.layers.items():
            print(
                f"{name}: {len(meta['files'])} files · {meta['size']} bytes · {meta['sha256']}",
                flush=True,
            )

    def apply(self, role, remote, fresh=False):
        if not fresh:
            remote(
                role,
                """cd /opt/stean
if ! sudo test -e /opt/stean/.persistent-workstation; then
  sudo sh -ec 'umask 077; test -f /var/backups/stean-original.tgz ||
    (tar czf /var/backups/stean-original.new modules platform profiles &&
    mv /var/backups/stean-original.new /var/backups/stean-original.tgz)'
fi""",
            )
        # Bootstrap with the local verified script, even on a completely empty seat.
        command = "sudo -n /usr/bin/python3 -I -B -c " + shlex.quote(
            Path(image_guest.__file__).read_text()
        )
        for name, flag in ((role, "--app"), ("fonts", "--fonts")):
            digest = self.layers[name]["sha256"]
            if (
                name == "fonts"
                and remote(role, f"cat {PRIVATE_FONT}/.version 2>/dev/null || true")
                == digest
            ):
                continue
            with (self.folder / (name + ".tar.gz")).open("rb") as stream:
                changes = remote(
                    role, f"{command} {role} {flag} {digest}", stream=stream
                )
            if name == "fonts":
                remote(
                    role,
                    f"sudo fc-cache -f {PRIVATE_FONT}; echo {digest} | sudo tee {PRIVATE_FONT}/.version >/dev/null",
                )
            print(f"{role} · {name} · {changes} files updated", flush=True)
        if self.edition == "bazzite":
            remote(role, "sudo touch /opt/stean/.portable-console")
        remote(role, "sudo touch /opt/stean/.persistent-workstation")
        self.check(role, remote, install=True)

    def check(self, role, remote, install=False):
        expected = dict(
            app=self.layers[role]["files"],
            fonts=self.layers["fonts"]["files"],
            edition=self.edition,
        )
        action = "--install" if install else "--check"
        result = json.loads(
            remote(
                role,
                f"sudo -n /usr/bin/python3 -I -B /opt/stean/platform/image_guest.py {role} {action}",
                json.dumps(expected).encode(),
            )
        )
        if result["app"] != len(expected["app"]) or result["fonts"] != len(
            expected["fonts"]
        ):
            raise ValueError("Incomplete guest image at " + role)
        print(
            f"{role} · {result['app']} files and {result['fonts']} fonts verified · {result['archived']} obsolete sources archived",
            flush=True,
        )
        return result
