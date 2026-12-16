"""Capture scope, object retention, media framing and live slide placement."""

from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "modules"
sys.path[:0] = list(
    map(str, [M / "desktop", M / "desktop/viewer", M / "guide", M / "telemetry"])
)
from media import objects, playback
import scene
import previews as p
from guide_catalog import map_data, button_map

FAKE = b"\xff\xd8\xff" + b"0" * 200 + b"\xff\xd9"
try:
    from PIL import Image
except ImportError:
    Image = None


def jpeg(size=(180, 120)):
    f = io.BytesIO()
    source = Image.new("RGB", size, "purple")
    source.save(f, format="JPEG", exif=b"Exif\0\0Private metadata")
    return f.getvalue()


class Previews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = button_map(map_data())

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.folder = self.tmp / "viewer"

    def store(self):
        guide = self.tmp / "state/cache/fixture-guide"
        guide.mkdir(parents=True)
        (guide / "fixtures.json").write_text(json.dumps(self.data))
        return objects.Store(self.tmp, self.tmp / "state", {})

    def test_real_tags_and_only_visual_names(self):
        keys = p.lookup(self.data)
        self.assertEqual(p.resolve(keys, "img", "Stean Studio · pilot"), "img/pilot")
        self.assertEqual(p.resolve(keys, "ss-space", ""), "ss/space/1")
        self.assertEqual(p.resolve(keys, "ss-space-3", ""), "ss/space/3")
        self.assertEqual(p.resolve(keys, "guide-pdf", ""), "guide/pdf")
        self.assertEqual(p.resolve(keys, "js-odd", ""), "js/odd")
        self.assertIsNone(p.resolve(keys, "img", "Other · pilot"))
        self.assertIsNone(p.resolve(keys, "js-unknown", ""))
        for name in (
            None,
            "",
            "js",
            "../",
            "js/.",
            "js/a.jpg",
            "ss/space/9",
            "game/exit",
            "spindle/focus",
            "img/list",
            "img/a/3",
            "ss//1",
            "sh/network",
            "dash/logs",
            "langfuse/summary",
            "js/a?b",
        ):
            self.assertFalse(p.supported(name))
        malformed = {"paths": {"↑": None, "bad": "img/pilot", "X": "js/odd"}}
        self.assertEqual(p.catalog(malformed), {"X": "js/odd"})
        for bad in (None, [], {"paths": []}, {}):
            with self.assertRaises(ValueError):
                p.catalog(bad)

    def test_all_pages_fit_without_overlapping_each_other_or_focus(self):
        boxes = p.slide_boxes(self.data)
        self.assertEqual(set(boxes), set(self.data["pages"].values()))
        for prefix, idx in self.data["pages"].items():
            self.assertTrue(boxes[idx])
            if prefix in self.data["bindings"]:
                box = p.WINDOW if prefix in p.catalog(self.data) else p.LEAF
                self.assertEqual(boxes[idx], [(prefix, box)])
                continue
            old = []
            for child, (x, y, w, h) in boxes[idx]:
                self.assertEqual(child[:-1], prefix)
                self.assertTrue(36 < x < x + w < 886 and 146 < y < y + h < 644)
                self.assertTrue(
                    all(
                        x + w <= a or a + c <= x or y + h <= b or b + d <= y
                        for a, b, c, d in old
                    )
                )
                old.append((x, y, w, h))

    def test_latest_switch_wins_per_branch_even_for_identical_files(self):
        paths = {"ABB": "js/odd", "ABX": "img/pilot", "XY": "game/foo"}
        stamps = [1700000000000000000 + i * 100000000 for i in range(3)]
        for idx, path in enumerate(paths.values()):
            p.receive(self.folder, path, FAKE, paths.values(), str(stamps[idx]))
        seen = p.inventory(self.folder, paths.values())
        self.assertEqual(seen["js/odd"], [sha256(FAKE).hexdigest(), stamps[0]])
        keys = ["A", "AB", "ABB", "XY"]
        results = list(p.visible(paths, [(k, 1) for k in keys], self.folder))
        self.assertEqual(
            [f.name for f, _ in results],
            ["img_pilot.jpg", "img_pilot.jpg", "js_odd.jpg", "game_foo.jpg"],
        )
        filename = self.folder / "img_pilot.jpg"
        filename.unlink()
        filename.symlink_to(self.folder / "js_odd.jpg")
        self.assertEqual(
            next(p.visible(paths, [("A", 1)], self.folder))[0].name, "js_odd.jpg"
        )
        self.assertNotIn("img/pilot", p.inventory(self.folder, paths.values()))
        for stamp in ("1", None, True, str(2**63)):
            with self.assertRaises(ValueError):
                p.receive(
                    self.folder,
                    "js/odd" if stamp is not None else "../bad",
                    FAKE,
                    paths.values(),
                    stamp,
                )

    def test_private_bounded_capture_queue(self):
        ids = []
        for _ in range(p.MAX_PENDING + 5):
            tag = p.enqueue(self.folder, FAKE)
            self.assertTrue(p.ticket(tag))
            ids.append(tag)
        self.assertEqual(len(list(self.folder.glob("*.jpg"))), p.MAX_PENDING)
        self.assertEqual(p.queued(self.folder, ids[-1]), FAKE)
        self.assertEqual(
            (self.folder / (ids[-1] + ".jpg")).stat().st_mode & 0o777, 0o600
        )
        for tag in (None, "../", "not-a-ticket", ids[0], "f" * 33):
            with self.assertRaises(ValueError):
                p.queued(self.folder, tag)
        for blob in (b"", b"a" * 180, FAKE[:-2], FAKE + b"x" * p.MAX_SIZE):
            with self.assertRaises(ValueError):
                p.enqueue(self.folder, blob)

    def test_skip_blank_and_downsize_at_capture(self):
        mock = Mock()
        mock.get_width.return_value = 1920
        mock.get_height.return_value = 1080
        small = mock.scale_simple.return_value
        small.get_pixels.return_value = b"00000"
        with self.assertRaises(ValueError):
            scene.encode(mock, Mock())
        small.get_pixels.return_value = bytes(range(20))
        small.get_has_alpha.return_value = False
        small.save_to_bufferv.side_effect = [
            (True, b"0" * (p.MAX_SIZE + 1)),
            (True, FAKE),
        ]
        self.assertEqual(scene.encode(mock, Mock()), FAKE)
        self.assertEqual(mock.scale_simple.call_args.args[:2], (1024, 576))

    @unittest.skipIf(Image is None, "Pillow required on the Strix host")
    def test_decode_dimensions_metadata_and_bounded_codec(self):
        raw = jpeg()
        self.assertIn(b"Private metadata", raw)
        clean = objects.normalize(raw)
        self.assertNotIn(b"Private metadata", clean)
        with Image.open(io.BytesIO(clean)) as decoded:
            self.assertEqual(decoded.size, (180, 120))
        for blob in (FAKE, jpeg((50, 112)), jpeg((1025, 400)), jpeg((200, 801))):
            with self.assertRaises((ValueError, OSError)):
                objects.normalize(blob)

    def test_argb_terminal_composited_before_jpeg(self):
        source = Mock()
        source.get_width.return_value = 944
        source.get_height.return_value = 760
        source.get_has_alpha.return_value = True
        source.scale_simple.return_value.get_pixels.return_value = bytes(range(20))
        pixbuf = Mock()
        target = pixbuf.Pixbuf.new.return_value
        target.save_to_bufferv.return_value = (True, FAKE)
        self.assertEqual(scene.encode(source, pixbuf), FAKE)
        pixbuf.Pixbuf.new.assert_called_once_with(
            pixbuf.Colorspace.RGB, False, 8, 944, 760
        )
        source.composite.assert_called_once_with(
            target, 0, 0, 944, 760, 0.0, 0.0, 1.0, 1.0, pixbuf.InterpType.NEAREST, 255
        )
        source.save_to_bufferv.assert_not_called()

    def test_nonblocking_dispatch_never_uses_viewer_as_source(self):
        store = self.store()
        name = "js/odd"
        tag = "1" * 32
        for role, path, ticket in (
            ("viewer", name, tag),
            ("left", [], tag),
            ("left", name, "abc"),
            ("right", "js/unknown", tag),
        ):
            self.assertFalse(store.submit(role, path, ticket))
        for role in ("viewer", "left", "right"):
            stream = playback.Stream(role, self.tmp, 6144, self.tmp)
            stream.previews = store
            for ask in (
                dict(preview=name, tag=tag),
                dict(preview=name, tag=tag, extra=1),
            ):
                stream.request(None, json.dumps(ask))
        for role in ("left", "right"):
            self.assertEqual(store.pending.get_nowait(), (role, name, tag))
        self.assertTrue(store.pending.empty())
        for _ in range(store.pending.maxsize):
            self.assertTrue(store.submit("left", name, tag))
        self.assertFalse(store.submit("left", name, tag))

    def test_readback_required_and_no_unrelated_keys(self):
        with patch.object(objects, "request", side_effect=[b"", b"different"]):
            with self.assertRaises(OSError):
                objects.put(None, "js/odd", FAKE)
        for method, key in (("DELETE", "js/odd"), ("PUT", ""), ("GET", "../outside")):
            with self.assertRaises(ValueError):
                objects.request(None, method, key)

    @unittest.skipIf(Image is None, "Pillow required on the Strix host")
    def test_rehydrate_empty_viewer_from_retained_bucket_after_rebuild(self):
        store = self.store()
        self.assertEqual(store.root, self.tmp / "assets/fixtures-s3")
        path = store.root / objects.BUCKET / "js/odd.jpg"
        path.parent.mkdir(parents=True)

        def s3(endpoint, method, key, content=None):
            self.assertEqual(key, "js/odd")
            if method == "PUT":
                path.write_bytes(content)
                return b""
            return path.read_bytes()

        def guest(role, verb, arg="", data=None):
            if (role, verb) == ("right", "pull"):
                return jpeg()
            self.assertEqual(role, "viewer")
            if verb == "list":
                return json.dumps(p.inventory(self.folder, store.names))
            self.assertEqual(verb, "push")
            p.receive(self.folder, arg, data, store.names, str(path.stat().st_mtime_ns))

        with (
            patch.object(objects, "request", side_effect=s3) as req,
            patch.object(store, "guest", side_effect=guest),
            patch.object(
                objects.shutil, "disk_usage", return_value=Mock(free=3 * 1024**3)
            ),
        ):
            store.upload("right", "js/odd", "c" * 32)
            self.assertEqual(req.call_count, 2)
            self.assertTrue(store.restore())
            self.assertEqual(req.call_count, 2)
            local = self.folder / "js_odd.jpg"
            local.unlink()
            store.submit("left", "js/odd", "a" * 32)
            self.assertFalse(store.restore())
            store.pending.get_nowait()
            self.assertTrue(store.restore())
            self.assertEqual(local.read_bytes(), path.read_bytes())
            self.assertEqual(req.call_count, 3)
            os.utime(local, ns=(0, 0))
            self.assertTrue(store.restore())
            self.assertEqual(req.call_count, 4)
            self.assertEqual(store.counter, 1)

    def test_hung_service_is_reaped_before_recovery(self):
        child = Mock()
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired("rclone", 4), 0]
        objects.Store.stop(child)
        child.terminate.assert_called_once()
        child.kill.assert_called_once()
        self.assertEqual(child.wait.call_count, 2)


if __name__ == "__main__":
    unittest.main()
