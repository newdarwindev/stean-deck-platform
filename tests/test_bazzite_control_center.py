import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / "modules" / "monitoring" / "bazzite-control"
spec = importlib.util.spec_from_file_location("bazzite_control_panel", ROOT / "panel.py")
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)


class BazziteControlCenter(unittest.TestCase):
    def test_remote_client_prevents_disable_before_confirm_or_command(self):
        for action in ("ssh-off", "rdp-off"):
            with (self.subTest(action=action),
                  patch.object(panel, "state", return_value="active"),
                  patch.object(panel, "rdp_port", return_value=3389),
                  patch.object(panel, "sockets", return_value=1),
                  patch.object(panel, "confirm") as confirm,
                  patch.object(panel, "cmd") as cmd):
                with self.assertRaisesRegex(ValueError, "active client"):
                    panel.service_action(action)
                confirm.assert_not_called()
                cmd.assert_not_called()

    def test_service_confirmation_rechecks_client(self):
        with (patch.object(panel, "state", return_value="active"),
              patch.object(panel, "sockets", side_effect=(0, 1)),
              patch.object(panel, "confirm", return_value=True),
              patch.object(panel, "cmd") as cmd):
            with self.assertRaisesRegex(ValueError, "received a connection"):
                panel.service_action("ssh-off")
            cmd.assert_not_called()

    def test_backlight_slider_uses_nonzero_driver_min_and_remembers(self):
        light = (2, dict(connector="eDP-1", min=5000,max=500000,value=125000))
        with TemporaryDirectory() as d, patch.object(panel, "backlight", return_value=light), patch.object(panel, "apply_backlight", return_value=(5000, True)) as apply:
            state = Path(d) / "saved"
            panel.set_brightness("brightness", 0, state)
            self.assertEqual(apply.call_args.args[-1], 5000)
            self.assertEqual(state.read_text(), "125000")
            at_min = (2, dict(light[1], value=5000))
            with patch.object(panel, "backlight", return_value=at_min):
                panel.set_brightness("normal", None, state)
            self.assertEqual(apply.call_args.args[-1], 125000)

    def test_volume_clamps_without_changing_mute(self):
        with patch.object(panel, "cmd") as cmd, patch.object(panel, "volume", return_value=(100, False)):
            panel.act("vol-up", None, Path("/tmp"))
        self.assertEqual(cmd.call_args.args[-1], "100%")
        self.assertIn("set-volume", cmd.call_args.args)

    def test_active_deck_hid_service_is_reported_before_gnome(self):
        with (patch.object(panel, "state", return_value="active"),
              patch.object(panel, "cmd", return_value="Steam Deck Quick Access + R1 display toggle") as cmd):
            self.assertEqual(panel.screen_binding(), "Quick Access (…) + R1")
            self.assertEqual(cmd.call_count, 1)
            self.assertIn("deck-screen-toggle.service", cmd.call_args.args)

    def test_active_unrecognized_service_does_not_claim_deck_chord(self):
        with (patch.object(panel, "state", return_value="active"),
              patch.object(panel, "cmd", side_effect=("unrecognized", "@as []"))):
            self.assertEqual(panel.screen_binding(), "Not mapped")

    def test_backlight_does_not_compensate_large_or_changed_display(self):
        m = dict(connector="eDP-1", min=4960, max=496000, value=185189)
        for next_reading, value in (((2, dict(m, value=146204)), (146204, False)),
                                    ((2, dict(m, value=188480)), (188480, True)),
                                    ((3, dict(m, value=188480)), None)):
            with self.subTest(next_reading=next_reading), patch.object(panel.time, "sleep"),                     patch.object(panel, "backlight", return_value=next_reading), patch.object(panel, "cmd") as cmd:
                if value is None:
                    with self.assertRaisesRegex(ValueError, "Display changed"):
                        panel.apply_backlight(2, m, 188480)
                else:
                    self.assertEqual(panel.apply_backlight(2, m, 188480), value)
                self.assertEqual(cmd.call_count, 1)
