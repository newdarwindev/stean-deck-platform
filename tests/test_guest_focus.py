"""Regressions for a covered focused game and attempts to query a missing bus."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/monitoring"))
import layout
from session_capabilities import prepare_gtk


class Focus(unittest.TestCase):
    def test_restore_only_still_active_windows_obscured_by_a_managed_frame(self):
        for active, order, raises in [
            ("0xb", "0xb, 0xa, 0xc", True),
            ("0xb", "0xa, 0xb, 0xc", False),
            ("0xa", "0xa, 0xb, 0xc", False),
            ("0x0", "0xb, 0xa, 0xc", False),
            ("gone", "", False),
        ]:
            props = f"_NET_ACTIVE_WINDOW(WINDOW): window id # {active}, 0x0\n_NET_CLIENT_LIST_STACKING(WINDOW): window id # {order}"
            with (
                self.subTest(active=active, order=order),
                patch.object(layout, "output", return_value=props) as output,
            ):
                layout.restore_foreground({"0x000a"})
                if raises:
                    output.assert_called_with("xdotool", "windowraise", "0xb")
                self.assertEqual(output.call_count, 1 + int(raises))

    def test_live_fixtures_follow_display_changes_without_moving_desktops(self):
        for w, h in ((597, 505), (761, 771), (956, 772), (1246, 1111)):
            self.assertEqual(
                layout.fixture_rect("tile-0-1", w, h), (4, 4, w - 8, h - 8)
            )
            first = layout.fixture_rect("tile-0-2", w, h)
            last = layout.fixture_rect("tile-1-2", w, h)
            self.assertEqual(first[0] + first[2] + 8, last[0])
            self.assertEqual(last[0] + last[2] + 4, w)
            self.assertEqual(
                layout.fixture_rect("native-1260-1200", w, h), (0, 0, w, h)
            )
        for invalid in ("tile-1-1", "tile-0-3", "native-0-0", "anything"):
            self.assertIsNone(layout.fixture_rect(invalid, 760, 765))
        rows = [
            "0x01 1 0 0 944 760 right Stean Arcade",
            "0x02 0 0 0 500 660 right Other",
        ]
        with (
            patch.object(
                layout,
                "output",
                side_effect=['_STEAN_LAUNCH(UTF8_STRING) = "js-odd"', "no such atom"],
            ),
            patch.object(layout, "place") as place,
        ):
            layout.refit_fixtures(rows, (0, 0, 761, 771))
            place.assert_called_once_with("0x01", (0, 0), (1, 4, 4, 753, 763))

    def test_do_not_start_unavailable_bridge_or_disable_existing_accessibility(self):
        with TemporaryDirectory() as d:
            base = {"XDG_DATA_HOME": d, "XDG_DATA_DIRS": d, "XDG_RUNTIME_DIR": d}
            env = base.copy()
            prepare_gtk(env)
            self.assertEqual(env["NO_AT_BRIDGE"], "1")
            for override in (
                dict(AT_SPI_BUS_ADDRESS="unix:test"),
                dict(NO_AT_BRIDGE="0"),
                {},
            ):
                if not override:
                    svc = Path(d) / "dbus-1/services/org.a11y.Bus.service"
                    svc.parent.mkdir(parents=True)
                    svc.touch()
                env = {**base, **override}
                prepare_gtk(env)
                self.assertEqual(env, {**base, **override})
