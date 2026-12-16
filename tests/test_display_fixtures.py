"""Named fixtures must address the current desktop with no prompt interpolation."""

from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1] / "modules/telemetry"
sys.path.insert(0, str(BASE))
import mock_display as show
from mock_llm import FIXTURES, turn_request, tool_arguments
from mock_prompts import contents


class TestDisplayFixtures(unittest.TestCase):
    def test_each_graphical_entry_invokes_one_named_command(self):
        catalog = contents(FIXTURES)
        commands = [
            ("..pdf", "guide-pdf"),
            ("..html", "guide-html"),
            ("...", "guide-both"),
        ]
        for family in set(show.FAMILIES) & catalog.keys():
            commands.extend(
                (f".{family} {name}", f"{family}-{name}") for name in catalog[family]
            )
        for i in (1, 2, 3):
            commands.append((f".ss orbits {i}", f"ss-orbits-{i}"))
        with patch("mock_llm.socket.gethostname", return_value="left"):
            for prompt, key in commands:
                with self.subTest(key=key):
                    item, tag, phase = turn_request(prompt)
                    self.assertEqual(phase, "tool")
                    self.assertEqual(item["display"], key)
                    self.assertNotIn(key, FIXTURES)
                    args = shlex.split(tool_arguments(item["id"])["cmd"])
                    self.assertEqual(args[1:], [str(BASE / "mock_display.py"), key])

                    def follow(output):
                        done, _, _ = turn_request(
                            [
                                dict(role="user", content=prompt),
                                dict(
                                    type="function_call_output",
                                    call_id=tag,
                                    output=output,
                                ),
                            ]
                        )
                        return done["reply"]

                    receipt = f"STEAN-APP {key} left opened"
                    self.assertIn("Opened on LEFT", follow(receipt))
                    self.assertNotIn("Opened on", follow(receipt + " invalid"))
                    self.assertNotIn(
                        "Opened on", follow(receipt.replace(" left ", " right "))
                    )

    def test_only_control_one_active_tagged_launch_in_the_requesting_guest(self):
        import fcntl
        from unittest.mock import call

        with patch("mock_llm.socket.gethostname", return_value="right"):
            for family in show.CONTROLLED:
                for action in show.CONTROLS:
                    item, _, phase = turn_request(f".{family} {action}")
                    self.assertEqual(
                        (item["display"], phase), (f"{family}-{action}", "tool")
                    )
        self.assertIn(
            "normal close",
            show.message("game-exit", "left", "STEAN-APP game-exit left closing"),
        )
        self.assertNotIn(
            "Closed",
            show.message("game-exit", "left", "STEAN-APP game-exit right closed"),
        )
        with (
            TemporaryDirectory() as d,
            patch.object(show.subprocess, "run") as run,
            patch.object(show.subprocess, "check_output") as props,
            patch.object(show, "windows") as windows,
        ):
            root = Path(d)
            f = root / "game-tiles.lock"
            f.write_text("0x42")
            windows.return_value = {"0x42": 2}
            self.assertEqual(show.control_window("game", "exit", root), "absent")
            props.assert_not_called()
            with f.open() as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                props.return_value = "WM_DELETE_WINDOW"
                self.assertEqual(show.control_window("game", "exit", root), "absent")
                run.assert_not_called()
                props.return_value = '_STEAN_LAUNCH(UTF8_STRING) = "game-tiles"\n'
                self.assertEqual(show.control_window("game", "exit", root), "manual")
                self.assertEqual(show.control_window("game", "focus", root), "focused")
                self.assertEqual(
                    [c.args[0][1] for c in run.call_args_list],
                    ["-ia", "windowraise"] * 2,
                )
                run.reset_mock()
                props.return_value += "WM_DELETE_WINDOW"
                windows.side_effect = [{"0x42": 2}, {}]
                self.assertEqual(show.control_window("game", "exit", root), "closed")
                self.assertEqual(
                    run.call_args_list,
                    [call(["wmctrl", "-ic", "0x42"], check=True, timeout=2)],
                )

    def test_control_guide_formats_and_desktop_exit_without_killing_shells(self):
        with patch("mock_llm.socket.gethostname", return_value="left"):
            for name, expect in [
                ("..pdf", "pdf"),
                ("..html", "html"),
                ("...", "both"),
                ("..", "both"),
                (".guide", "both"),
            ]:
                key = "guide-" + expect + "-exit"
                turn = turn_request(name + " exit")
                self.assertEqual(turn[0]["display"], key)
                self.assertIn(
                    "Closed",
                    show.message(key, "left", "STEAN-APP " + key + " left closed"),
                )
            self.assertEqual(turn_request(".dash exit")[0]["dash"], "tile")
            self.assertEqual(
                turn_request(".viewer exit")[0]["reply"],
                turn_request(".viewer reset")[0]["reply"],
            )
            self.assertEqual(turn_request(".mlab exit")[0]["display"], "mlabs-exit")
        with patch.object(
            show, "control_window", side_effect=["absent", "closed"]
        ) as close:
            self.assertEqual(show.close_guides("both-exit", Path("/demo")), "closed")
            self.assertEqual(
                [c.args[-1] for c in close.call_args_list], ["pdf", "html"]
            )

    def test_launch_rejects_untrusted_arguments_before_talking_to_tmux(self):
        with patch.object(show, "local_display") as display:
            for key in (
                "game-unlisted",
                "guide-others",
                "ss-orbits-0",
                "ss-orbits-4",
                "game-xvier;id",
                "game-../etc",
                "sh-links",
                "guide-pdf\n",
            ):
                with self.assertRaises(ValueError):
                    show.request(key)
            display.assert_not_called()

    def test_targeted_request_has_no_new_service_or_inherited_environment(self):
        with TemporaryDirectory() as t:
            folder = Path(t)

            def run(argv, **kwargs):
                self.assertEqual(
                    argv[:7], ["tmux", "-N", "-L", "default", "run-shell", "-b", "-t"]
                )
                self.assertEqual(argv[7], "codex-agents:")
                self.assertIn("exec /usr/bin/env -i", argv[-1])
                self.assertNotIn("systemd", argv[-1])
                words = shlex.split(argv[-1])
                token = words[words.index("game-xjump") + 1]
                self.assertRegex(token, r"^[0-9a-f]{32}$")
                (folder / token).write_text("opened")

            with (
                patch.object(show, "runtime", return_value=folder),
                patch.object(
                    show, "local_display", return_value={"XDG_RUNTIME_DIR": t}
                ),
                patch.object(subprocess, "run", side_effect=run),
            ):
                self.assertEqual(show.request("game-xjump"), "opened")
            self.assertFalse(list(folder.iterdir()))

    def test_standalone_emacs_closes_its_game_and_uses_guest_colors(self):
        from mock_sources import source

        with (
            patch.object(show.arcade, "install", return_value=([], "state")),
            patch.object(show.arcade, "sandbox", return_value=["bwrap"]),
        ):
            args = show.emacs(Path("snake.el"))
        self.assertIn(
            "(with-current-buffer (window-buffer) (setq-local stean-snake-standalone t))",
            args,
        )
        self.assertIn("(menu-bar-mode -1)", " ".join(args))
        self.assertNotIn(":background", source("elisp", "snake")[2])
        self.assertGreater(
            show.terminal_size("emacs", 956, 772)[1],
            show.terminal_size("emacs", 640, 545)[1],
        )

    def test_html_pages_are_standalone_and_keyed_by_game(self):
        from mock_sources import source

        seen = set()
        for name, item in show.entries("js").items():
            lang, hint, page = source("js", name)
            self.assertEqual(lang, "html")
            self.assertIn(hint, page)
            self.assertIn("<canvas", page)
            self.assertIn(f'Number("{item["mode"]}")', page)
            self.assertIn("--tint: " + item["tint"], page)
            self.assertIn("default-src 'none'", page)
            self.assertNotRegex(page, r"@[A-Z]+[ ]*@|https?://|<script[^>]+src")
            self.assertIn("function paint()", page)
            self.assertIn("function move(", page)
            seen.add((item["engine"], item["mode"]))
        self.assertEqual(len(seen), 30)

    def test_guide_does_not_open_a_partial_or_blank_pair(self):
        with (
            TemporaryDirectory() as t,
            patch.object(show, "GUIDE_ROOT", Path(t)),
            patch.object(show, "reader") as reader,
            patch.object(show, "browser") as browser,
        ):
            (Path(t) / "stean-fixtures.pdf").touch()
            with self.assertRaises(FileNotFoundError):
                list(show.spawn("guide-both", Path(t)))
            reader.assert_not_called()
            browser.assert_not_called()

    def test_art_gallery_has_every_cell_and_valid_distinct_vectors(self):
        import struct
        import xml.etree.ElementTree as ET
        from fixtures.img import scenes

        book = show.entries("img")
        self.assertEqual(len(book), 30)
        for sheet in ("atlas", "blueprints"):
            data = (show.ROOT / "img" / (sheet + ".png")).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (1254, 1254))
            self.assertEqual(
                sorted(
                    item["cell"] for item in book.values() if item.get("sheet") == sheet
                ),
                list(range(9)),
            )
        diagrams = [
            scenes.draw(item["scene"]) for item in book.values() if "scene" in item
        ]
        self.assertEqual(len(set(diagrams)), 12)
        self.assertTrue(all(ET.fromstring(v).tag.endswith("svg") for v in diagrams))

    def test_gallery_requires_exact_selection_acknowledgment(self):
        with (
            patch.object(show.subprocess, "run") as send,
            patch.object(
                show.subprocess,
                "check_output",
                return_value='_NET_WM_NAME(UTF8_STRING) = "Stean Studio · rail"',
            ),
            patch.object(show.time, "sleep"),
        ):
            self.assertFalse(show.select_art("0x71", "garden"))
            self.assertTrue(show.select_art("0x71", "rail"))
            self.assertEqual(send.call_args.args[0][-2:], ["_STEAN_ART", "rail"])
            with self.assertRaises(ValueError):
                show.select_art("0x71", "invalid")

    def test_window_detection_ignores_the_progress_indicator(self):
        class Program:
            pid = 20

            def poll(self):
                return None

        class Overlay:
            pid = 21

        frames = [
            {"main": 0, "progress": 21},
            {"main": 0, "progress": 21, "game": 2},
            {"main": 0, "progress": 21, "game": 2},
        ]
        with (
            patch.object(show, "windows", side_effect=frames),
            patch.object(show.time, "sleep"),
        ):
            self.assertEqual(show.mapped(Program(), {"main": 0}, [Overlay()]), "game")
