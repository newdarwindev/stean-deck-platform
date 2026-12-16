"""No missing fixtures, overlapping controls, external traffic or stale downloads."""

from io import BytesIO
import json
import hashlib
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/guide"), str(ROOT / "platform")]
from build_guide import website
from guide_catalog import button_map, map_data, commands, FIXTURES
from guide_catalog import fixture_path
from controller_art import COLORS, KEYS, silhouettes, svg
from editions import BAZZITE, STRIX
from steam_art import STEAM_KEYS
import fixture_guide
from mock_prompts import direct_reply, contents


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = map_data()
        cls.rows = list(commands(cls.data))

    def test_every_button_sequence_identifies_one_existing_prompt(self):
        seen = set()
        typed = set()
        for row in self.rows:
            code = row["buttons"]
            self.assertRegex(code, "^[ABXYZ↑→←↓]{2,5}$")
            self.assertFalse(
                any(code.startswith(s) or s.startswith(code) for s in seen)
            )
            self.assertNotIn(row["cmd"], typed)
            seen.add(code)
            typed.add(row["cmd"])
            item = direct_reply([row["cmd"]], FIXTURES)
            self.assertTrue(item)
            self.assertNotIn(item.get("id"), ("directory-help", "tts-help"), row["cmd"])
            self.assertFalse(
                item.get("reply", "").startswith("No such fixture."), row["cmd"]
            )
        self.assertEqual(self.data["routes"], len(seen))
        for family, book in contents(FIXTURES).items():
            self.assertIn(f".{family} list", typed)
            for key in book:
                for suffix in (
                    [" 1", " 2", " 3"]
                    if family == "ss"
                    else [" Warm jazz"]
                    if family == "tts" and key.startswith("music")
                    else [" Hello"]
                    if family == "tts"
                    else [""]
                ):
                    self.assertIn(f".{family} {key}{suffix}", typed)

    def test_fixture_permalinks_exclude_arguments_and_page_numbers(self):
        paths = button_map(self.data)["paths"]
        self.assertEqual(len(paths), len(set(paths.values())))
        self.assertEqual(paths["←XAA"], "js/orchard")
        self.assertEqual(fixture_path(".tts lj A private sentence"), "tts/lj")
        self.assertEqual(fixture_path(".tts music-flex Warm jazz"), "tts/music-flex")
        self.assertEqual(fixture_path(".ss space 2"), "ss/space/2")
        with self.assertRaises(ValueError):
            fixture_path(".js ../demo")

    def test_physical_shapes_convey_each_button_without_colour(self):
        self.assertEqual(COLORS["X"], COLORS["Y"])
        self.assertNotEqual(COLORS["B"], COLORS["A"])
        self.assertLess(KEYS["B"][2], KEYS["A"][2])
        self.assertGreater(KEYS["X"][3], KEYS["X"][2])
        self.assertLess(KEYS["Y"][3], KEYS["Y"][2])
        self.assertEqual(KEYS["Start"][2], KEYS["Start"][3])
        for key in ("X", "Y"):
            self.assertIn("<path ", silhouettes()[key])

    def test_steam_hardware_uses_menu_view_and_round_buttons_in_a_diamond(self):
        from xml.etree.ElementTree import fromstring

        self.assertEqual(set(STEAM_KEYS), set(KEYS))
        for layout in (BAZZITE, STRIX):
            hardware = fromstring(svg(layout))
            labels = {
                s.attrib["data-key"]: s.attrib["aria-label"]
                for s in hardware.iter()
                if "data-key" in s.attrib
            }
            self.assertEqual(labels, layout.labels)
            self.assertEqual(len(labels), 12)
        x, y, w, h = STEAM_KEYS["A"]
        self.assertEqual(w, h)
        self.assertEqual({STEAM_KEYS[k][2:] for k in "ABXY"}, {(w, h)})
        self.assertEqual(STEAM_KEYS["Y"][0], x)
        self.assertLess(STEAM_KEYS["Y"][1], y)
        self.assertLess(STEAM_KEYS["X"][0], x)
        self.assertGreater(STEAM_KEYS["B"][0], x)
        self.assertEqual(STEAM_KEYS["B"][1], STEAM_KEYS["X"][1])
        self.assertIn("<circle", silhouettes(BAZZITE)["X"])
        self.assertNotIn(">Z<", silhouettes(BAZZITE)["Z"])

    def test_publications_share_commands_and_preserve_target_permalinks(self):
        self.assertNotEqual(BAZZITE.url, STRIX.url)
        for layout, other in ((STRIX, BAZZITE), (BAZZITE, STRIX)):
            profile = json.loads(
                (ROOT / "profiles" / (layout.target + ".json")).read_bytes()
            )
            self.assertEqual(layout.controller, profile["controller"])
            data = map_data(layout.target)
            machine = button_map(data)
            self.assertEqual(machine["url"], layout.url)
            self.assertEqual(machine["controller"], layout.public())
            self.assertEqual(machine["bindings"], button_map(self.data)["bindings"])
            page = website(data)
            for file in fixture_guide.FILES:
                if file != "index.html":
                    self.assertIn('href="' + layout.base + file + '"', page)
            self.assertIn('data-base="' + other.base + '"', page)
            self.assertNotRegex(page, r"@[A-Z_]+@")
            self.assertIn(f"{layout.left} · Left", page)
            self.assertIn(f"{layout.right} · Right", page)
            self.assertIn(f"{layout.quick} · Guide", page)

    def test_reviewed_publication_assets_are_bound_to_one_release(self):
        import gallery
        from unittest.mock import patch

        spec = json.loads((ROOT / "modules/guide/gallery.json").read_bytes())
        rows = list(gallery.approved(self.data, spec))
        self.assertGreaterEqual(len(rows), 6)
        for key, digest, url in rows:
            self.assertTrue(url.startswith(gallery.URL + spec["release"] + "/"))
            self.assertTrue(url.endswith("/" + key.replace("/", "-") + ".jpg"))
            self.assertRegex(digest, "^[a-f0-9]{64}$")
        for bad in (
            {"files": {"../path": "e" * 64}},
            {"files": {"langfuse/tokens": "a" * 64}},
            {"files": {"js/odd": "invalid"}},
            {"release": "other"},
        ):
            with self.assertRaises(ValueError):
                list(gallery.approved(self.data, {**spec, **bad}))
        blob = b"\xff\xd8\xff" + b"0" * 200 + b"\xff\xd9"
        digest = hashlib.sha256(blob).hexdigest()
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(gallery.subprocess, "run") as fetch,
        ):
            folder = Path(d)
            entry = folder / (digest + ".jpg")
            entry.write_bytes(blob)
            row = ("js/odd", digest, rows[0][2])
            self.assertEqual(gallery.obtain(row, folder), ("js/odd", blob))
            fetch.assert_not_called()
            entry.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                gallery.obtain(row, folder)
            self.assertEqual(entry.read_bytes(), b"changed")
        html = website(self.data, {"js/odd": blob})
        self.assertIn("img-src data:", html)
        self.assertIn("data:image/jpeg;base64,", html)
        self.assertNotIn(gallery.URL, html)

    def test_website_is_self_contained_and_copy_only(self):
        site = website(self.data)
        obj = re.search(
            r'<script id="catalog" type="application/json">(.*?)</script>', site
        )
        self.assertEqual(json.loads(obj[1]), self.data)
        self.assertNotRegex(
            site,
            r"(?i)<(?:audio|video|img|iframe|link|script src=)|fetch\(|XMLHttpRequest|WebSocket\(",
        )
        self.assertIn("default-src 'none'", site)
        for btn in "ABXY↑→↓←LRZ":
            self.assertIn(f'data-key="{btn}"', site)

    def test_machine_readable_map_preserves_exact_prompts_and_button_order(self):
        data = button_map(self.data)
        self.assertEqual(data["version"], 1)
        self.assertEqual(
            list(data["bindings"].items()),
            [(i["buttons"], i["cmd"]) for i in self.rows],
        )
        self.assertEqual(data["bindings"]["ZA"], "..")
        for key in "↑→←↓Z":
            self.assertIn(key, data["hints"])
        for key in data["hints"]:
            self.assertTrue(any(code.startswith(key) for code in data["bindings"]), key)
            self.assertNotIn(key, data["bindings"])

    def test_publish_only_the_bound_files_and_verify_both_guests(self):
        parts = {
            "index.html": b"<!doctype html><p>offline</p>",
            "fixtures.json": json.dumps(
                dict(
                    version=1,
                    bindings={"ZA": ".."},
                    pdfSHA256=hashlib.sha256(b"%PDF-2").hexdigest(),
                ),
                separators=(",", ":"),
            ).encode(),
            "stean-controller.pdf": b"%PDF-2",
            "stean-fixtures.pdf": b"%PDF-1",
        }
        with self.assertRaises(ValueError):
            fixture_guide.encode("new", {**parts, "stean-controller.pdf": b"%PDF-3"})
        payload = fixture_guide.encode("new", parts)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "guide"
            fixture_guide.receive(BytesIO(payload), folder, "new")
            guest = Mock()
            hashes = fixture_guide.verify_guests(folder, "new", guest)
            self.assertEqual(
                [call.args[0] for call in guest.call_args_list],
                ["left", "right", "viewer"],
            )
            self.assertEqual(
                set(hashes),
                {"guide/" + f for f in parts},
            )
            for data, source in [
                (payload[:-1], "new"),
                (payload + b"x", "new"),
                (payload, "old"),
                (payload.replace(b"offline", b"altered"), "new"),
            ]:
                with self.assertRaises(ValueError):
                    fixture_guide.receive(BytesIO(data), folder, source)
                self.assertEqual(
                    (folder / "index.html").read_bytes(), parts["index.html"]
                )
            with self.assertRaises(ValueError):
                fixture_guide.verified(folder, "old")
            (folder / "index.html").write_text("stale")
            with self.assertRaises(ValueError):
                fixture_guide.verified(folder, "new")
