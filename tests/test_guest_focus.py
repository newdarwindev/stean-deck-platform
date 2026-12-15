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
