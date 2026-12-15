"""Exercise offline media, restricted launch paths and non-destructive staging."""

from collections import Counter
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/telemetry"))
from fixtures import arcade
from mock_sources import source

spec = importlib.util.spec_from_file_location(
    "staging", ROOT / "modules/desktop/media/acquire.py"
)
staging = importlib.util.module_from_spec(spec)
spec.loader.exec_module(staging)


class TestArcade(unittest.TestCase):
    def test_sources_and_all_the_generated_installers(self):
        urls = staging.sources(arcade.LOCK)
        self.assertGreater(len(urls), 150)
        self.assertTrue(
            all(
                u.startswith(
                    (
                        "https://deb.debian.org/debian/pool/main/",
                        "https://raw.githubusercontent.com/",
                    )
                )
                for u in urls.values()
            )
        )
        games = arcade.BOOKS["game"]
        for kind in ("Terminal", "2D", "OpenGL"):
            self.assertGreaterEqual(
                Counter(g["kind"] for g in games.values())[kind], 10
            )
        self.assertEqual(len(arcade.BOOKS["ss"]), 30)
        hacks = set()
        for family, items in arcade.BOOKS.items():
            for name, item in items.items():
                with self.subTest(family=family, name=name):
                    packages = arcade.packages(family, name)
                    self.assertTrue(set(packages) <= set(arcade.LOCK["packages"]))
                    self.assertEqual(
                        set(packages), set(sum(arcade.layers(family, name), []))
                    )
                    lang, _, script = source(family, name)
                    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
                    self.assertIn(f"install {family} {name}", script)
                    self.assertIn(f"play {family} {name}", script)
                    self.assertEqual(lang, "bash")
                    if family == "ss":
                        for variant in (1, 2, 3):
                            cmd = arcade.program(family, name, variant)
                            self.assertIn("-window", cmd)
                            self.assertNotIn("-root", cmd)
                            hacks.add(cmd[0])
        self.assertEqual(len(hacks), 90)
        self.assertIn("-3", arcade.program("game", "flooder"))

    def test_emulators_only_launch_their_specific_local_rom_and_license(self):
        games = arcade.BOOKS["game"]
        paired = {k for k, item in games.items() if item.get("rom")}
        self.assertEqual(paired, {"falling", "flooder", "tiles"})
        urls = staging.sources(arcade.LOCK)
        for name in paired:
            rom = arcade.LOCK["roms"][name]
            self.assertEqual(
                arcade.program("game", name)[-1],
                "/run/player/" + Path(rom["path"]).name,
            )
            self.assertIn(rom["commit"], urls[rom["sha256"]])
            self.assertTrue(urls[rom["licenseSHA256"]].endswith("/LICENSE"))
            with (
                TemporaryDirectory() as tmp,
                patch.object(arcade, "layers", return_value=[]),
            ):
                root = Path(tmp)
                state = root / "saves" / f"game-{name}"
                state.mkdir(parents=True)
                save = state / Path(rom["path"]).name
                save.write_bytes(b"existing")
                arcade.install("game", name, root, root)
                self.assertEqual(save.read_bytes(), b"existing")
                with self.assertRaises(ValueError):
                    arcade.transient_rom(name, root, root)

                def download(family, key, requested, base, folder):
                    self.assertEqual(requested, ["rom"])
                    for data in (b"rom", b"copyright"):
                        (folder / sha256(data).hexdigest()).write_bytes(data)

                with (
                    patch.object(arcade, "download", download),
                    patch.dict(
                        rom,
                        sha256=sha256(b"rom").hexdigest(),
                        licenseSHA256=sha256(b"copyright").hexdigest(),
                    ),
                ):
                    cmd = arcade.transient_rom(name, root, None)
                    descriptors = arcade.inherited(cmd)
                    try:
                        self.assertEqual(
                            [os.read(fd, 100) for fd in descriptors],
                            [b"rom", b"copyright"],
                        )
                        self.assertEqual(list((root / "incoming").iterdir()), [])
                    finally:
                        for fd in descriptors:
                            os.close(fd)
        with self.assertRaises(ValueError):
            arcade.program("ss", "orbits", 4)

    def test_corrupt_cache_is_never_extracted_or_silently_overwritten(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = sha256(b"expected").hexdigest()
            path = root / key
            path.write_bytes(b"old")
            with self.assertRaises(ValueError):
                arcade.media(key, root)
            with self.assertRaises(ValueError):
                staging.cache_file(root, key, "ignored")
            self.assertEqual(path.read_bytes(), b"old")
            path.write_bytes(b"expected")
            self.assertEqual(arcade.media(key, root), path)
        for bad in (
            "pool/non-free/p.deb",
            "pool/main/../p.deb",
            "https://invalid/p.deb",
        ):
            with self.assertRaises(ValueError):
                staging.sources(
                    dict(packages={"bad": dict(file=bad, sha256=key)}, roms={})
                )

    def test_private_runtime_never_mounts_a_home_or_an_external_display(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cmd = arcade.sandbox([root], root, False, {"PRIVATE": "do not pass"})
            self.assertIn("--unshare-all", cmd)
            self.assertIn("--clearenv", cmd)
            self.assertNotIn(str(Path.home()), cmd)
            self.assertNotIn("PRIVATE", cmd)
            self.assertNotIn("DISPLAY", cmd)
            with self.assertRaises(ValueError):
                arcade.sandbox([root], root, True, {"DISPLAY": "other:0"})

    def test_transfers_are_on_demand_and_requests_cannot_name_paths(self):
        with TemporaryDirectory() as tmp:
            calls = []

            def remote(role, cmd, stream=None):
                calls.append((role, cmd))
                return "[]"

            staging.audio(Path(tmp), remote)
            self.assertEqual(len(calls), 4)
            self.assertTrue(
                all(cmd.endswith("missing sound playback") for _, cmd in calls)
            )
            self.assertEqual(list(Path(tmp).iterdir()), [])
        for group in [["../deb"], ["rom"], ["https://example.com"], None, {}, [0]]:
            with self.assertRaises(ValueError):
                staging.selection("game", "2048", group)
        for family, name in (
            ("game", "falling"),
            ("game", "2048"),
            ("guide", "pdf"),
            ("elisp", "emacs"),
            ("sound", "playback"),
        ):
            groups = arcade.groups(family, name)
            for group, files in groups.items():
                self.assertEqual(staging.selection(family, name, [group]), set(files))

    def test_keyboard_is_ready_on_first_use_and_never_overwrites_a_player(self):
        with TemporaryDirectory() as temp:
            state = Path(temp)
            arcade.first_pad(state)
            pad = state / ".config/nestopia/input.conf"
            self.assertIn("start = 65293", pad.read_text())
            self.assertIn("right = 65363", pad.read_text())
            self.assertIn(pad.read_text(), source("game", "falling")[2])
            pad.write_text("start = 120")
            arcade.first_pad(state)
            self.assertEqual(pad.read_text(), "start = 120")

    def test_windowed_size_tracks_the_actual_guest(self):
        from mock_display import terminal_size

        for w, h in ((636, 572), (678, 548), (956, 772), (1276, 1148)):
            size = arcade.program("ss", "orbits", 1, (w, h))[-1]
            x, y = map(int, size.split("x"))
            self.assertLess(x, w)
            self.assertLess(y, h)
            self.assertGreater(
                terminal_size("2048", w, h)[1], terminal_size("bastet", w, h)[1]
            )
            scale = int(arcade.program("game", "flooder", 1, (w, h))[1][1:])
            self.assertLess(144 * scale, h)
            self.assertLess(160 * scale, w)

    def test_partial_downloads_are_removed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(arcade, "download", side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    arcade.install("game", "2048", None, root)
            self.assertEqual(list((root / "incoming").iterdir()), [])
