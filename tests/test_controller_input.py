"""Hardware-independent tests of the exact gamepad path and focus limits."""

from pathlib import Path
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
