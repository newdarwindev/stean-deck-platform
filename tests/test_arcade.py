"""Exercise offline media, restricted launch paths and non-destructive staging."""

from collections import Counter
from hashlib import sha256
import importlib.util
import json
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

spec = importlib.util.spec_from_file_location("staging", ROOT / "platform/arcade.py")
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
                "/home/player/" + Path(rom["path"]).name,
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
                with self.assertRaises(ValueError):
                    arcade.install("game", name, root, root)
                self.assertEqual(save.read_bytes(), b"existing")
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

    def test_only_missing_files_are_sent_and_both_copies_are_hashed(self):
        lock = json.loads(staging.LOCK.read_text())
        digest = next(iter(staging.sources(lock)))
        calls = []

        def remote(role, cmd, data=None):
            if not data:
                return digest if role == "left" else ""
            self.assertIn("sha256sum -c --strict", cmd)
            self.assertIn(digest.encode(), data)
            calls.append((role, "checked"))

        def push(role, files, where):
            self.assertEqual(where, staging.DEST)
            self.assertEqual(digest in files, role == "right")
            calls.append((role, "pushed"))

        with (
            TemporaryDirectory() as tmp,
            patch.object(staging, "cache_file", return_value="staged"),
        ):
            staging.stage(Path(tmp), remote, push)
        self.assertEqual(
            calls, [(r, a) for r in ("left", "right") for a in ("pushed", "checked")]
        )
