"""Build and reapply the Steam desktop layers locally. No Deck or VM writes."""

import hashlib
import json
import os
import runpy
import shutil
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1] / name)
    for name in ("platform", "modules/hypervisor", "modules/desktop")
]
import fixture_guide
import image_guest
import images
import pad_input
import ui_packages
from controller import portable_ui
from fingerprint import fingerprint
from lab_profile import load_profile

root = Path(__file__).resolve().parents[1]
os.umask(0o077)
with tempfile.TemporaryDirectory() as work:
    base = Path(work)
    state = base / "state"
    cache = state / "cache"
    cache.mkdir(mode=0o700, parents=True)
    profile = load_profile(root / "profiles/bazzite.json")
    approved = portable_ui()
    files = ui_packages.installed_sources(approved)
    print("reviewed programs", len(files))
    assert len(files) == 5
    print("rendering guide")
    from io import BytesIO

    source = fingerprint(root)
    docs = fixture_guide.payload(source, "bazzite")
    fixture_guide.receive(BytesIO(docs), cache / "fixture-guide", source)
    with ui_packages.bundle(approved) as stream:
        ui_packages.stage(stream, state, portable=True)
    available = ui_packages.reference_fonts()
    for name, digest in json.loads((root / "platform/fonts.json").read_text()).items():
        path = available.get(name, Path.home() / "Library/Fonts" / name)
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            shutil.copyfile(path, cache / name)
    group = images.Images(state, profile, build=True)
    group.describe()
    verify = images.Images(state, profile, build=True)
    assert group.digest == verify.digest
    for role in profile["roles"]:
        folder = base / role / "opt/stean"
        calls = []
        for name, dest in (
            (role, folder),
            ("fonts", base / role / "usr/local/share/fonts/stean"),
        ):
            d = group.layers[name]
            for i in range(2):
                with (group.folder / (name + ".tar.gz")).open("rb") as f:
                    changed = image_guest.install(
                        f, d["sha256"], dest, owner=os.getuid()
                    )
                    assert changed == (len(d["files"]) if i == 0 else 0)
                    calls.append(changed)
            actual = (
                set(image_guest.managed_files(dest))
                if name == role
                else {p.name for p in dest.iterdir()}
            )
            assert actual == set(d["files"])
            image_guest.compare(dest, d["files"], actual, owner=os.getuid())
        print(role, "copy then reapply, fonts then reapply", calls)
        if role == "kiosk":
            assert not (folder / "guide").exists()
            continue
        fi = folder / "guide/fixtures.json"
        data = json.loads(fi.read_bytes())
        assert data["controller"]["id"] == "steam"
        assert data["controller"]["labels"]["Z"] == "View"
        if role == "viewer":
            assert (
                hashlib.sha256(
                    (folder / "guide/stean-controller.pdf").read_bytes()
                ).hexdigest()
                == data["pdfSHA256"]
            )
            continue
        plugin = runpy.run_path(
            str(folder / "packaged/codex-fixture-pad/skills/fixture-pad/scripts/pad.py")
        )
        mapping = plugin["load"](fi)
        buttons = pad_input.mapping(
            ["E:ID_VENDOR_ID=28de", "E:ID_MODEL_ID=1205"], "steam"
        )
        reverse = {val: key for key, val in buttons.items()}
        for keys, prompt in mapping["bindings"].items():
            encoded = keys.translate(str.maketrans("↑→↓←", "URDL"))
            events = b"".join(
                pad_input.EVENT.pack(0, 0, 1, reverse[letter], flag)
                for letter in encoded
                for flag in (1, 2, 0)
            )
            got = (
                pad_input.edges(events, {}, buttons)
                .decode()
                .translate(str.maketrans("URDL", "↑→↓←"))
            )
            assert plugin["lookup"](mapping, got)["prompt"] == prompt
        print(
            role,
            "Steam events through packaged plugin passed",
            len(mapping["bindings"]),
        )
    assert not (base / "viewer/opt/stean/guide/index.html").exists()
    print("Steam controller staging and image replay passed")
