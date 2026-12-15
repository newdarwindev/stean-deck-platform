"""Never accept XTEST slaves or the power switch as actual desktop input."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/viewer"))
import input_seat


LIST = """Virtual core pointer id=2 [master pointer (3)]
Virtual core XTEST pointer id=4 [slave pointer (2)]
Virtual core XTEST keyboard id=5 [slave keyboard (3)]
Power Button id=6 [slave keyboard (3)]
VirtualPS/2 VMware VMMouse id=7 [slave  pointer  (2)]
AT Translated Set 2 keyboard id=8 [slave  keyboard (3)]"""
ENABLED = 'Device Node (262):    "/dev/input/event1"\nDevice Enabled (176):\t1'


class SeatTests(unittest.TestCase):
    def test_probe_targets_only_an_isolated_window(self):
        import input_check

        for env in (
            {"DISPLAY": ":0", "STEAN_PRIVATE_TEST": "1"},
            {"DISPLAY": ":1"},
            {},
        ):
            with (
                patch.dict("os.environ", env, clear=True),
                patch("input_check.run") as run,
            ):
                with self.assertRaises(RuntimeError):
                    input_check.exercise(None, 3)
                run.assert_not_called()
        for w, h in [
            (1280, 800),
            (1365, 769),
            (1920, 1080),
            (1920, 1200),
            (2560, 1600),
        ]:
            for role in ["left", "right", "viewer"]:
                x, y = input_check.point(role, w, h)
                if role == "viewer":
                    self.assertGreater(y - 52, h * 72 // 100)
                    self.assertLess(y + 52, h)
                else:
                    self.assertEqual(x < w // 2, role == "left")
                    self.assertLess(y + 52, h * 72 // 100)
        for fn, args in [
            (input_check.point, (1920, 1080)),
            (input_check.remote, ("cmd",)),
        ]:
            with self.assertRaises(ValueError):
                fn("host", *args)

    def test_existing_driverless_image_is_rejected(self):
        props = Mock(return_value=ENABLED)
        self.assertFalse(input_seat.devices(LIST.split("VirtualPS")[0], props))
        props.assert_not_called()
        self.assertEqual(input_seat.devices(LIST, props), {"pointer", "keyboard"})
        self.assertEqual(
            input_seat.devices(
                LIST, lambda n: ENABLED if n == "7" else ENABLED[:-1] + "0"
            ),
            {"pointer"},
        )
        self.assertFalse(input_seat.devices(LIST, lambda n: "Device Enabled (10): 1"))

    def test_private_enrollment_probe_and_partial_migration(self):
        source = (
            Path(__file__).resolve().parents[1] / "platform/refresh.py"
        ).read_text()
        self.assertIn(
            "sudo test -e /var/lib/stean/managed-viewer && DISPLAY=:0 python3", source
        )
        self.assertNotIn("/var/lib/stean/", Path(input_seat.__file__).read_text())
        with (
            patch("input_seat.socket.gethostname", return_value="viewer"),
            patch("input_seat.Path.exists", return_value=True),
            patch("input_seat.managed_seat", return_value=True),
            patch(
                "input_seat.output",
                side_effect=[LIST.split("VirtualPS")[0], "Name: Xfwm4"],
            ),
            patch("input_seat.connected", return_value={"pointer", "keyboard"}),
            patch("input_seat.time.sleep"),
            patch("builtins.print"),
            patch("input_seat.subprocess.run") as run,
        ):
            input_seat.activate()
            self.assertEqual(
                run.call_args.args[0],
                ["sudo", "systemctl", "try-restart", "lightdm.service"],
            )

    def test_only_an_unlocked_managed_viewer_may_restart_for_driver_activation(self):
        for active, inputs in (
            (False, set()),
            (True, {"pointer", "keyboard"}),
            (True, {"keyboard"}),
        ):
            with (
                patch("input_seat.socket.gethostname", return_value="viewer"),
                patch("input_seat.Path.exists", return_value=True),
                patch("input_seat.managed_seat", return_value=active),
                patch("input_seat.output", return_value=LIST if inputs else ""),
                patch("input_seat.subprocess.run") as run,
            ):
                input_seat.activate()
                run.assert_not_called()
        for locked, service in (
            ("yes", "lightdm-autologin"),
            ("no", "lightdm-greeter"),
            ("no", "lightdm-autologin"),
        ):
            source = f"Name=deck\nType=x11\nService={service}\nLockedHint={locked}\nActive=yes"
            with patch("input_seat.output", side_effect=["c1", source]):
                self.assertEqual(
                    input_seat.managed_seat(),
                    locked == "no" and service == "lightdm-autologin",
                )
