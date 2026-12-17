import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch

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


class ControllerChords(unittest.TestCase):
    def detect(self, *frames):
        events = []
        with patch.object(deck.time, "sleep"):
            deck.monitor(io.BytesIO(b"".join(frame(*keys) for keys in frames)),
                         lambda: events.append("screen"), lambda: events.append("foreground"))
        return events

    def test_both_mappings_trigger_once_per_fresh_combination(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((), (q, s), (q, s), (), (q, r), (q, r), (), (q, s), (q,), ()),
                         ["foreground", "screen", "foreground"])

    def test_existing_held_chord_and_triple_pressed_do_not_fire_on_release(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((q, s), (q, s), (), (q, r, s), (q, r), (),
                                     (q, r, s), (q, s), (), (q, r)),
                         ["screen"])

    def test_foreground_waits_for_release_of_both_buttons(self):
        q, s = deck.QUICK, deck.STEAM
        self.assertEqual(self.detect((), (q, s), (q,), (q,)), [])
        self.assertEqual(self.detect((), (q, s), (s,), ()), ["foreground"])

    def test_no_focus_for_single_unrelated_input(self):
        self.assertEqual(self.detect((), (deck.QUICK,), (deck.STEAM,), (deck.R1,), ()), [])


    def test_triple_requires_full_release_before_any_chord(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((), (q, r, s), (q, r), (q, s), (q, r), (),
                                     (q, r), (q,), (q, s), (), (q, s), (s,), ()),
                         ["screen", "foreground"])

    def test_r1_cancels_pending_focus_without_firing_display(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((), (q, s), (q,), (q, r), (), (q, r), ()), ["screen"])

    def test_nearby_stock_buttons_are_not_written_or_forwarded(self):
        q, s, r = deck.QUICK, deck.STEAM, deck.R1
        self.assertEqual(self.detect((), (s,), (), (q,), (), (r,), (), (s, r), ()), [])

    def test_r1_can_toggle_again_while_quick_access_remains_held(self):
        q, r = deck.QUICK, deck.R1
        self.assertEqual(self.detect((), (q, r), (q, r), (q,), (q, r), (q, r), ()),
                         ["screen", "screen"])


    def test_toggle_dispatch_cooldown_suppresses_measured_request_bursts(self):
        # Measured live gaps included 253, 309, 481, and 629 ms. None should
        # be treated as a separate toggle inside the same debounce window.
        ts = iter((.10, .352526, .661475, 1.142762, 1.771762, 3.13, 3.17, 4.54))
        events = []
        dispatch = deck.toggle_once_per_interval(lambda: events.append("toggle"), lambda: next(ts))
        for i in range(8):
            dispatch()
            self.assertEqual(len(events), 1 if i < 5 else 2 if i < 7 else 3)
