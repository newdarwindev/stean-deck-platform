import importlib.util
import io
import json
import socket
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "modules/desktop/deck-screen/deck-screen-toggle.py"
spec = importlib.util.spec_from_file_location("deck_screen", source)
deck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deck)


def frame(*buttons):
    report = bytearray(64)
    report[:4] = bytes([1, 0, 9, 64])
    for i, bit in buttons:
        report[i] |= bit
    return deck.HEADER + b" " + report.hex(" ").encode() + b"\n"


class ButtonFeed(unittest.TestCase):
    def test_only_digital_deck_fields_have_lights(self):
        # Independently exercise one report bit at a time, in wire order.
        fields = {
            8: "R2 L2 R1 L1 Y B X A",
            9: "UP RIGHT LEFT DOWN VIEW STEAM MENU L5",
            10: "R5 L_PAD R_PAD - - - L3 -",
            11: "- - R3 - - - - -",
            13: "- L4 R4 - - - - -",
            14: "- - QUICK - - - - -",
        }
        seen = set()
        for index in range(8, 64):
            for bit, key in enumerate(fields.get(index, "- " * 8).split()):
                sock = Mock()
                publish = deck.ButtonFeed(sock)
                report = bytearray(64)
                report[index] = 1 << bit
                publish(report)
                data, flags, path = sock.sendto.call_args.args
                expected = [] if key == "-" else [key]
                seen.update(expected)
                self.assertEqual(json.loads(data), {"sample": 1, "held": expected})
                self.assertEqual((flags, path), (socket.MSG_DONTWAIT, deck.FEED))
        self.assertEqual(len(seen), 24)
        svg = ET.parse(ROOT / "modules/desktop/deck-live/web/deck.svg")
        self.assertEqual({e.get("data-key") for e in svg.iter() if "data-key" in e.attrib}, seen)

    def test_heartbeat_drops_motion_and_touch_and_recovers_from_send_failure(self):
        clock = iter((0, 0.01, 0.49, 0.5, 0.6))
        sock = Mock()
        sock.sendto.side_effect = [FileNotFoundError, BlockingIOError, None]
        publish = deck.ButtonFeed(sock, clock=lambda: next(clock))
        report = bytearray(64)
        publish(report)
        report[13], report[10], report[48] = 0xC0, 0x18, 255
        publish(report)
        publish(report)
        publish(report)
        report[13] |= 6
        publish(report)
        self.assertEqual(
            [json.loads(call.args[0]) for call in sock.sendto.call_args_list],
            [
                {"sample": 1, "held": []},
                {"sample": 2, "held": []},
                {"sample": 3, "held": ["L4", "R4"]},
            ],
        )

    def test_monitor_and_real_private_datagrams_run_together(self):
        with (
            tempfile.TemporaryDirectory() as stage,
            socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server,
            socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client,
            patch.object(deck.time, "sleep"),
        ):
            path = str(Path(stage) / "feed")
            server.bind(path)
            server.settimeout(1)
            pressed = frame((10, 1))
            events = []
            deck.monitor(
                io.BytesIO(frame() + pressed * 2 + frame()),
                self.fail,
                self.fail,
                self.fail,
                events.append,
                deck.ButtonFeed(client, path, clock=lambda: 0),
            )
            self.assertEqual(events, ["R5"])
            self.assertEqual(
                [json.loads(server.recv(1024)) for _ in range(3)],
                [
                    {"sample": 1, "held": []},
                    {"sample": 2, "held": ["R5"]},
                    {"sample": 3, "held": []},
                ],
            )


class ControllerChords(unittest.TestCase):
    def detect(self, *frames):
        events = []
        with patch.object(deck.time, "sleep"):
            deck.monitor(
                io.BytesIO(b"".join(frame(*keys) for keys in frames)),
                lambda: events.append("screen"),
                lambda: events.append("foreground"),
                lambda step: events.append("right" if step == 1 else "left"),
                events.append,
            )
        return events

    def test_both_mappings_trigger_once_per_fresh_combination(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(
            self.detect((), (q, s), (q, s), (), (q, r), (q, r), (), (q, s), (q,), ()),
            ["foreground", "screen", "foreground"],
        )

    def test_existing_held_chord_and_triple_pressed_do_not_fire_on_release(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(
            self.detect((q, s), (q, s), (), (q, r, s), (q, r), (), (q, r, s), (q, s), (), (q, r)),
            ["screen"],
        )

    def test_foreground_waits_for_release_of_both_buttons(self):
        q, s = deck.QUICK, deck.STEAM
        self.assertEqual(self.detect((), (q, s), (q,), (q,)), [])
        self.assertEqual(self.detect((), (q, s), (s,), ()), ["foreground"])

    def test_no_focus_for_single_unrelated_input(self):
        self.assertEqual(self.detect((), (deck.QUICK,), (deck.STEAM,), (deck.R1,), ()), [])

    def test_triple_requires_full_release_before_any_chord(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(
            self.detect(
                (),
                (q, r, s),
                (q, r),
                (q, s),
                (q, r),
                (),
                (q, r),
                (q,),
                (q, s),
                (),
                (q, s),
                (s,),
                (),
            ),
            ["screen", "foreground"],
        )

    def test_r1_cancels_pending_focus_without_firing_display(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((), (q, s), (q,), (q, r), (), (q, r), ()), ["screen"])

    def test_steam_and_quick_do_not_turn_into_bumper_taps(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((), (s,), (), (q,), (), (r,), (), (s, r), ()), ["right"])

    def test_local_bumpers_take_one_step_on_clean_release(self):
        left, right = (8, 0x08), (8, 0x04)
        self.assertEqual(self.detect((left,), (), (right,), (right,)), [])
        self.assertEqual(
            self.detect((), (left,), (left,), (), (), (right,), (), (right,), ()),
            ["left", "right", "right"],
        )
        self.assertEqual(self.detect((), (left,), (left, right), (right,), ()), [])
        self.assertEqual(self.detect((), (left,), (right,), ()), [])
        for extra in (deck.STEAM, deck.QUICK, (8, 0x80), (9, 0x01), (11, 0x04)):
            self.assertEqual(self.detect((), (left,), (left, extra), (left,), ()), [])
        # Finger contact and stick movement are not button presses.
        self.assertEqual(self.detect((), (left, (13, 0xC0), (10, 0x18), (48, 1)), ()), ["left"])

    def test_screen_chord_cancels_workspace_in_either_order(self):
        q, r = deck.QUICK, deck.R1
        for start in (r, q):
            for finish in (q, r):
                self.assertEqual(self.detect((), (start,), (q, r), (finish,), ()), ["screen"])

    def test_grip_edges_do_not_repeat_or_fire_at_startup(self):
        for button, key in [((13, 2), "L4"), ((9, 128), "L5"), ((13, 4), "R4"), ((10, 1), "R5")]:
            self.assertEqual(
                self.detect((button,), (button,), (), (button,), (button,), (), (button,)),
                [key, key],
            )
            self.assertEqual(self.detect((), (deck.R1,), (deck.R1, button), (deck.R1,), ()), [key])
        self.assertEqual(
            self.detect((), ((13, 6), (9, 128), (10, 1)), ((13, 6),), (), ((13, 2),)),
            ["L4", "L5", "R4", "R5", "L4"],
        )

    def test_rear_dispatch_has_exactly_four_local_bus_messages(self):
        with patch.object(deck.subprocess, "run") as run:
            for key, target, action in [
                ("L4", "strix", "screenshot"),
                ("L5", "strix-incoming-rdp", "screenshot"),
                ("R4", "strix", "next-workspace"),
                ("R5", "strix-incoming-rdp", "next-workspace"),
            ]:
                deck.capture_rear(key)
                run.assert_called_once_with(
                    deck.BUS + ["emit", *deck.REAR_SIGNAL, key, target, action],
                    check=True,
                    timeout=2,
                )
                run.reset_mock()
            with self.assertRaises(KeyError):
                deck.capture_rear("STEAM")
            run.assert_not_called()
            run.side_effect = OSError
            with self.assertLogs(level="WARNING"):
                deck.capture_rear("R5")

    def test_workspace_uses_only_session_display_and_clamps_to_live_edges(self):
        display = {"DISPLAY": ":9", "XAUTHORITY": "/run/user/1234/session"}
        session = json.dumps({**display, "UNRELATED": "ignored"})
        for current, count, direction, target in [
            (0, 2, 1, 1),
            (1, 2, -1, 0),
            (1, 4, 1, 2),
            (0, 2, -1, None),
            (1, 2, 1, None),
            (0, 1, 1, None),
        ]:
            with (
                patch.object(
                    deck.subprocess,
                    "check_output",
                    side_effect=["b false", session, f"{current}\n{count}\n"],
                ),
                patch.object(deck.subprocess, "run") as run,
            ):
                deck.workspace(direction)
                if target is None:
                    run.assert_not_called()
                else:
                    run.assert_called_once_with(
                        ["/usr/bin/xdotool", "set_desktop", str(target)],
                        env=display,
                        check=True,
                        timeout=2,
                    )

    def test_locked_or_missing_desktop_does_not_send_an_action(self):
        with patch.object(deck.subprocess, "run") as run:
            with patch.object(deck.subprocess, "check_output", return_value="b true") as read:
                deck.workspace(1)
                self.assertEqual(read.call_count, 1)
            for bad in [
                OSError(),
                "{}",
                "invalid",
                '{"DISPLAY":"remote:0","XAUTHORITY":"/dev/null"}',
            ]:
                with (
                    patch.object(deck.subprocess, "check_output", side_effect=["b false", bad]),
                    self.assertLogs(level="WARNING"),
                ):
                    deck.workspace(-1)
            with self.assertRaises(ValueError):
                deck.workspace(2)
            run.assert_not_called()

    def test_partial_malformed_and_unrelated_reports_are_ignored(self):
        good = frame((13, 2))
        parts = [
            frame(),
            b"noise\n" + good[:-4] + b"\n",
            good.replace(b"09 40", b"08 40"),
            good[:-4] + b"zz\n",
            good[:41],
            good[41:],
            b"",
        ]
        stream = Mock()
        stream.read.side_effect = parts
        with patch.object(deck.time, "sleep"):
            frames = list(deck.reports(stream))
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[-1][13], 2)

    def test_r1_can_toggle_again_while_quick_access_remains_held(self):
        q, r = deck.QUICK, deck.R1
        self.assertEqual(
            self.detect((), (q, r), (q, r), (q,), (q, r), (q, r), ()), ["screen", "screen"]
        )

    def test_toggle_dispatch_cooldown_suppresses_measured_request_bursts(self):
        # Measured live gaps included 253, 309, 481, and 629 ms. None should
        # be treated as a separate toggle inside the same debounce window.
        ts = iter((0.10, 0.352526, 0.661475, 1.142762, 1.771762, 3.13, 3.17, 4.54))
        events = []
        dispatch = deck.toggle_once_per_interval(lambda: events.append("toggle"), lambda: next(ts))
        for i in range(8):
            dispatch()
            self.assertEqual(len(events), 1 if i < 5 else 2 if i < 7 else 3)
