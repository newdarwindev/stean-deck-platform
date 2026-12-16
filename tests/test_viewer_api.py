"""The Viewer only accepts local, explicitly enabled layout commands."""

from pathlib import Path
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/desktop/viewer"), str(ROOT / "modules/telemetry")]
import viewer_api as api
import viewer_tiles as tiles
from mock_prompts import direct_reply


class Controls(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for key, path in [("LINK", "bin/stean-viewer"), ("RUNTIME", "runtime")]:
            change = patch.object(api, key, self.root / path)
            change.start()
            self.addCleanup(change.stop)
        self.layout = api.Layout()

    def test_only_installs_on_request_and_preserves_unrelated_paths(self):
        self.assertFalse(api.enabled())
        with self.assertRaises(ValueError):
            api.call("status")
        api.install()
        api.install()
        self.assertTrue(api.enabled())
        api.uninstall()
        api.LINK.write_text("mine")
        with self.assertRaises(FileExistsError):
            api.install()
        api.uninstall()
        self.assertEqual(api.LINK.read_text(), "mine")
        api.LINK.unlink()
        api.LINK.symlink_to(self.root / "unrelated")
        with self.assertRaises(FileExistsError):
            api.install()
        api.uninstall()
        self.assertTrue(api.LINK.is_symlink())

    def test_login_runs_the_visible_delay_before_install(self):
        folder = Path(api.__file__).parent
        autostart = (folder / "managed-workspace").read_text()
        installer = (folder / "install-commands").read_text()
        self.assertLess(
            autostart.index("start stean-desktop"), autostart.index("install-commands")
        )
        self.assertIn("--execute /bin/bash", installer)
        self.assertIn("test -t 1", installer)
        self.assertIn("flock -n", installer)
        self.assertLess(installer.index("echo "), installer.index("sleep 5"))
        self.assertLess(
            installer.index("sleep 5"), installer.index('python3 "$api" install')
        )

    def test_copy_only_no_remote_calls(self):
        self.assertGreaterEqual(len(api.COMMANDS), 30)
        for key in api.COMMANDS:
            reply = direct_reply([f".viewer {key}"], {})
            self.assertEqual(set(reply), {"reply", "id"})
            text = reply["reply"]
            self.assertIn("local Ubuntu Viewer", text)
            self.assertNotIn("ssh ", text)
            self.assertIn(
                "viewer_api.py install" if key == "install" else f"stean-viewer {key}",
                text,
            )

    def test_odd_and_even_layouts_without_gaps_or_pixel_loss(self):
        for width, height in [
            (1280, 800),
            (1365, 769),
            (1920, 1080),
            (1920, 1200),
            (2560, 1600),
        ]:
            for action in (
                "grow-left",
                "left-wide",
                "swap",
                "grow-left",
                "shell-room",
                "screen-room",
                "normal-height",
                "smaller-shell",
                "bigger-shell",
                "grow-right",
                "right-wide",
                "unswap",
                "balanced",
                "reset",
            ):
                self.layout.execute(action, {}, width, height)
                l, r, term = self.layout.rectangles(width, height).values()
                first, last = sorted((l, r))
                self.assertEqual(first[:2], (0, 0))
                self.assertEqual(last[:2], (first[2], 0))
                self.assertEqual(last[2] + first[2], width)
                self.assertEqual(first[3], last[3])
                self.assertGreaterEqual(min(first[2], last[2]), 600)
                self.assertEqual(term, (0, last[3], width, height - last[3]))
                self.assertGreaterEqual(term[3], 190)
            self.assertTrue(self.layout.standard)
            self.assertEqual(
                self.layout.rectangles(width, height), tiles.targets(width, height)
            )

    def test_private_round_trip_expiry_and_disable(self):
        api.install()
        folder = api.directory()
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = [pool.submit(api.call, name) for name in ("swap", "left-wide")]
            deadline = time.monotonic() + 3
            while (
                not all(job.done() for job in replies) and time.monotonic() < deadline
            ):
                self.layout.poll({}, 1920, 1080)
                time.sleep(0.02)
            for job in replies:
                self.assertIn("Requested", job.result())
        self.assertEqual(
            self.layout.rectangles(1920, 1080)["Left RDP"], (768, 0, 1152, 777)
        )
        for token, delay, name in [
            ("a" * 32, -1, "reset"),
            ("x", 5, "reset"),
            ("a" * 32, 8.4, "reset"),
            ("a" * 32, 2, "reset;echo"),
        ]:
            api.publish(folder / "request", [token, time.monotonic() + delay, name])
            self.layout.poll({}, 1920, 1080)
            self.assertFalse(self.layout.standard)
        self.assertFalse(json.loads((folder / "response").read_text())[1])
        api.uninstall()
        self.layout.poll({}, 1920, 1080)
        self.assertTrue(self.layout.standard)

    def test_pane_commands_preserve_remote_shells_and_zoom(self):
        rows = {"SSH Workbench": ("0xdd",)}
        with patch.object(
            api, "query", return_value="%2 right 0 1 97\n%10 left 1 1 97\n"
        ) as query:
            self.layout.execute("zoom-right", rows, 1920, 1080)
            query.assert_any_call("tmux", "select-pane", "-Z", "-t", "%2")
            self.assertFalse(
                any("resize-pane" in call.args for call in query.call_args_list)
            )
            self.layout.execute("even-panes", rows, 1920, 1080)
            query.assert_any_call("tmux", "resize-pane", "-Z", "-t", "%10")
            query.assert_any_call(
                "tmux", "select-layout", "-t", api.WINDOW, "even-horizontal"
            )
            self.assertFalse(
                any("send-keys" in call.args for call in query.call_args_list)
            )
        with patch.object(
            api, "query", return_value="%2 right 0 0 97\n%10 right 1 0 97\n"
        ):
            with self.assertRaises(ValueError):
                api.panes()

    def test_custom_tiler_removes_cell_increment_and_deducts_actual_extents(self):
        props = "_NET_FRAME_EXTENTS(CARDINAL) = 2, 2, 3, 2\nresize increment: 3"
        with patch.object(tiles, "query", return_value=props) as q:
            tiles.fit_custom(
                {"SSH Workbench": ("0x3",)}, tiles.targets(1365, 769, left=60)
            )
            q.assert_any_call("xprop", "-id", "0x3", "-remove", "WM_NORMAL_HINTS")
            q.assert_called_with("wmctrl", "-ir", "0x3", "-e", "0,0,553,1361,211")
