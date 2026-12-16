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
                    else [" Hello"]
                    if family == "tts"
                    else [""]
                ):
                    self.assertIn(f".{family} {key}{suffix}", typed)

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
