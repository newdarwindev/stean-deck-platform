"""Hardware-independent tests of the exact gamepad path and focus limits."""

from pathlib import Path
import os
import sys
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "modules/desktop"
sys.path[:0] = list(map(str, [D, D / "target", D / "viewer", ROOT / "modules/guide"]))
import pad_input as host
import controller_input as viewer
import pad as target
from guide_catalog import button_map, map_data


class Controller(unittest.TestCase):
    def test_joysticks_only(self):
        self.assertTrue(host.joystick(["E:ID_INPUT_JOYSTICK=1"]))
        for props in [
            [],
            ["E:ID_INPUT_KEYBOARD=1"],
            ["E:ID_INPUT_JOYSTICK=1", "E:ID_INPUT_MOUSE=1"],
        ]:
            self.assertFalse(host.joystick(props))

    def test_edges_held_chords_axes_and_reset(self):
        state = {}

        def send(*events):
            return host.edges(
                b"".join(host.EVENT.pack(0, 0, *ev) for ev in events), state
            )

        self.assertEqual(send((1, 0x136, 1), (1, 0x135, 1), (1, 0x130, 1)), b"[ZA")
        self.assertEqual(send((1, 0x130, 2), (1, 0x130, 1), (1, 0x130, 0)), b"")
        self.assertEqual(send((1, 0x130, 1), (1, 0x137, 1)), b"A]")
        self.assertEqual(
            send((3, 16, -1), (3, 16, -1), (3, 16, 0), (3, 17, 1), (1, 28, 1)), b"LD"
        )
        self.assertEqual(send((0, 3, 0)), b"S")
        self.assertEqual(state, {})

    def test_horipad_s_matches_printed_letters_and_reserved_shoulders(self):
        props = [
            "E:ID_VENDOR_ID=0f0d",
            "E:ID_MODEL_ID=00c1",
            "E:ID_MODEL=HORIPAD_S",
            "E:ID_INPUT_JOYSTICK=1",
        ]

        def key(code, down=1):
            return host.EVENT.pack(0, 0, 1, code, down)

        buttons = host.mapping(props)
        self.assertEqual(
            host.edges(b"".join(key(k) for k in range(0x130, 0x13E)), {}, buttons),
            b"YBAX[]ZZS",
        )
        # Z then A opens the directory. Repeats while held are not more actions.
        state = {}
        self.assertEqual(
            host.edges(
                key(0x137) + key(0x132) + key(0x132) + key(0x132, 2), state, buttons
            ),
            b"ZA",
        )
        self.assertEqual(host.edges(key(0x132, 0) + key(0x132), state, buttons), b"A")
        for prop in props[:3]:
            self.assertIs(host.mapping([p for p in props if p != prop]), host.BUTTONS)
        self.assertEqual(host.edges(key(0x130) + key(0x132) + key(0x134), {}), b"AY")

    def test_no_focus_no_input(self):
        for bad in ("Right RDP", "Other", ""):
            with patch.object(viewer, "query", return_value=bad) as run:
                viewer.press("A", Mock())
                run.assert_called_once()
        with patch.object(
            viewer, "query", side_effect=["SSH Workbench", "%3 right 1 0 0 1 1"]
        ) as run:
            viewer.press("B", Mock())
            self.assertEqual(run.call_count, 2)
        with patch.object(viewer, "query") as run:
            for invalid in ["!", ".", "1", "AB", ";", "-", ""]:
                viewer.press(invalid, Mock())
            run.assert_not_called()

    def test_steam_button_calls_internal_screenshot_without_terminal_input(self):
        preview = Mock()
        with patch.object(viewer, "internal_screenshot") as screenshot:
            viewer.press("P", preview)
        preview.clear.assert_called_once()
        screenshot.assert_called_once_with()

    def test_internal_screenshot_uses_private_viewer_capture(self):
        with patch.object(viewer.subprocess, "Popen") as run:
            viewer.internal_screenshot()
        args, kwargs = run.call_args
        self.assertTrue(args[0][-2].endswith("/capture.py"))
        self.assertEqual(args[0][-1], "screen")
        self.assertEqual(kwargs["env"]["DISPLAY"], ":0")
        self.assertEqual(
            kwargs["env"]["XDG_RUNTIME_DIR"], f"/run/user/{os.getuid()}"
        )
        self.assertTrue(kwargs["start_new_session"])

    def test_map_and_pdf_remain_synchronized(self):
        data = button_map(map_data())
        preview = viewer.Index(data)
        preview.show = Mock()
        preview.update("Z", "right", 0.0)
        preview.update("A", "left", 1.0)
        self.assertEqual(preview.show.call_args.args[0], 1)
        preview.update("U", "left", 2.0)
        preview.update("A", "left", 13.0)
        self.assertEqual(preview.show.call_args.args[0], 1)
        for seq in data["bindings"]:
            preview.update("S", "left", 1.0)
            for i, key in enumerate(seq):
                preview.update(viewer.CODES[target.BUTTONS.index(key)], "left", i + 2)
                self.assertEqual(
                    preview.show.call_args.args[0], data["pages"][seq[: i + 1]]
                )
            self.assertEqual(preview.path, "")
        conf = (D / "target/pad.conf").read_text()
        for i in range(len(viewer.CODES)):
            self.assertIn(f"\\e[85;{910 + i}~", conf)
            self.assertIn(f"User{910 + i} run-shell", conf)

    def test_steam_deck_and_controller_use_view_menu_and_shoulders(self):
        def key(k, value=1):
            return host.EVENT.pack(0, 0, 1, k, value)

        for model in ("1102", "1142", "1205", "1302", "1303", "1304", "1305", "11ff"):
            node = ["E:ID_VENDOR_ID=28de", "E:ID_MODEL_ID=" + model]
            self.assertIs(host.mapping(node), host.STEAM)
        self.assertIs(host.mapping(["E:ID_MODEL=Steam_Virtual_Gamepad"]), host.STEAM)
        self.assertIs(host.mapping(["E:ID_MODEL_ID=028e"], "steam"), host.STEAM)
        # hid-steam (Deck and contemporary Steam Controllers) reports letters
        # BTN_X, BTN_Y, View=SELECT, Menu=START and four digital directions.
        events = [
            0x136,
            0x137,
            0x13A,
            0x130,
            0x131,
            0x133,
            0x134,
            0x13B,
            0x13C,
            0x220,
            0x223,
            0x221,
            0x222,
        ]
        self.assertEqual(
            host.edges(b"".join(map(key, events)), {}, host.STEAM), b"[]ZABXYSPURDL"
        )
        self.assertEqual(
            host.edges(
                b"".join(
                    key(k) for k in (0x135, 0x138, 0x139, 0x13D, 0x13E, 0x126)
                ),
                {},
                host.STEAM,
            ),
            b"",
        )
        hat = host.EVENT.pack(0, 0, 3, 17, -1)
        neutral = host.EVENT.pack(0, 0, 3, 17, 0)
        state = {}
        self.assertEqual(
            host.edges(
                hat + key(0x220) + neutral + key(0x220, 0) + hat, state, host.STEAM
            ),
            b"UU",
        )

    def test_physical_steam_input_resolves_every_strix_mnemonic(self):
        original = button_map(map_data("strix"))
        handheld = button_map(map_data("bazzite"))
        for section in ("bindings", "hints", "pages", "paths"):
            self.assertEqual(original[section], handheld[section])
        self.assertEqual(handheld["controller"]["labels"]["Z"], "View")
        self.assertEqual(handheld["controller"]["labels"]["Start"], "Menu")
        self.assertEqual(handheld["controller"]["labels"]["L"], "L1")
        self.assertEqual(handheld["controller"]["labels"]["R"], "R1")
        self.assertNotEqual(original["url"], handheld["url"])
        wire = {v: k for k, v in host.STEAM.items()}
        for seq, cmd in original["bindings"].items():
            events = b""
            for label in seq:
                code = wire[viewer.CODES[target.BUTTONS.index(label)]]
                events += b"".join(host.EVENT.pack(0, 0, 1, code, i) for i in (1, 2, 0))
            actual = host.edges(events, {}, host.STEAM).decode()
            resolved = "".join(target.BUTTONS[viewer.CODES.index(k)] for k in actual)
            self.assertEqual(handheld["bindings"][resolved], cmd)

    def test_tmux_hints_speak_the_target_legends(self):
        def lookup(data, seq):
            return {"next": {"Z": "List", "B": "Next"}}

        for target_id, key in (("bazzite", "View"), ("strix", "Z")):
            data = button_map(map_data(target_id))
            with (
                patch.object(target, "plugin", return_value=(lookup, data)),
                patch.object(target, "tmux", return_value="") as tmux,
                patch.object(target, "composer", return_value=True),
            ):
                target.press("%1", len(target.BUTTONS))
                self.assertIn(key + " Guide", tmux.call_args.args[-1])
                target.press("%1", target.BUTTONS.index("Z"))
                self.assertIn(key + " List", tmux.call_args.args[-1])
                self.assertFalse(
                    any("send-keys" in c.args for c in tmux.call_args_list)
                )

    def test_preview_dismisses_on_lost_focus_timeout_or_an_unreadable_pane(self):
        index = viewer.Index({"pages": {"Z": 2, "ZA": 3}, "bindings": {"ZA": {}}})
        index.show = Mock()
        for new in (None, ("%11", "left"), ("%10", "right"), OSError(), ValueError()):
            with (
                self.subTest(new=new),
                patch.object(
                    viewer, "active", side_effect=[("%10", "left"), new]
                ) as focus,
            ):
                self.assertTrue(index.update("Z", "left", 2, "%10"))
                self.assertTrue(index.current(2.1))
                self.assertFalse(index.current(2.2))
                index.clear()
                self.assertIsNone(index.owner)
                self.assertFalse(index.path)
                self.assertFalse(index.current(2.3))
                self.assertEqual(focus.call_count, 2)
                self.assertTrue(index.update("A", "left", 3, "%10"))
                self.assertEqual(index.show.call_args.args, (1, "left"))
                index.clear()
        self.assertTrue(index.update("Z", "left", 5, "%10"))
        self.assertTrue(index.update("Z", "left", 6, "%11"))
        self.assertFalse(index.update("A", "left", 7, "%11"))
        self.assertEqual(index.show.call_args.args, (3, "left"))
        with patch.object(viewer, "active", return_value=("%11", "left")) as check:
            self.assertTrue(index.current(8.7))
            self.assertFalse(index.current(8.9))
            self.assertEqual(check.call_count, 1)
        self.assertTrue(index.update("A", "left", 9, "%11"))

    def test_ssh_input_carries_only_the_pressed_key(self):
        with (
            patch.object(viewer, "active", return_value=("%41", "left")),
            patch.object(viewer, "query") as run,
        ):
            session = Mock()
            session.update.return_value = False
            viewer.press("Z", session)
            args = run.call_args.args
            self.assertIn("#{==:#{pane_id},%41}", args)
            self.assertEqual(args[-1], "send-keys -t %41 -H 1b 5b 38 35 3b 39 31 38 7e")

    def test_idle_composer_and_exact_draft_only(self):
        state = "1 0 codex 1 2 1"
        empty = "\n› Ask Codex to do anything\n"
        for cur, body, want, ok in [
            (state, empty, "", True),
            ("1 0 bash 1 2 1", empty, "", False),
            ("1 1 codex 1 2 1", empty, "", False),
            ("0 0 codex 1 2 1", empty, "", False),
            (state, "\n› draft", "", False),
            (state, "esc to interrupt" + empty, "", False),
            (state, "\n› 1. Approve", "", False),
            ("1 0 codex 1 4 1", "\n› ..", "..", True),
            ("1 0 codex 1 4 1", "\n› hi", "..", False),
        ]:
            with patch.object(target, "tmux", side_effect=[cur, body]):
                self.assertEqual(target.composer("%0", want), ok)

    def test_expiry_and_change_during_submission_never_press_return(self):
        stamp = int(time.monotonic())
        self.assertEqual(target.previous("Z:" + str(stamp), stamp), "Z")
        self.assertFalse(target.previous("Z:1", 20))
        self.assertFalse(target.previous("L:0", 1))
        result = lambda data, seq: {"prompt": ".."}
        with (
            patch.object(target, "tmux", return_value="Z:" + str(stamp)) as run,
            patch.object(target, "composer", side_effect=[True, True] + [False] * 12),
            patch.object(target, "plugin", return_value=(result, {})),
            patch("time.sleep"),
        ):
            target.press("%0", 0)
            self.assertFalse(any("Enter" in call.args for call in run.call_args_list))
