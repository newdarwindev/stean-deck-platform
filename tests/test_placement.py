"""Host placement without a graphical desktop on the test controller."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop"))
from placement import (
    configure_display,
    accept_input,
    before_mapping,
    fullscreen_on_secondary_monitor,
)


class PlacementTests(TestCase):
    def test_primary_and_secondary_with_and_without_a_reported_primary(self):
        for count, primary, expected in [
            (1, 0, None),
            (2, 0, 1),
            (3, 2, 0),
            (2, None, 1),
        ]:
            with self.subTest(count=count, primary=primary):
                monitors = [object() for _ in range(count)]
                window = Mock()
                display = window.get_display.return_value
                display.get_n_monitors.return_value = count
                display.get_monitor.side_effect = monitors.__getitem__
                display.get_primary_monitor.return_value = (
                    monitors[primary] if primary is not None else None
                )
                display.get_monitor_at_point.return_value = monitors[0]
                fullscreen_on_secondary_monitor(window)
                if expected is None:
                    window.fullscreen.assert_called_once_with()
                    window.fullscreen_on_monitor.assert_not_called()
                else:
                    window.fullscreen_on_monitor.assert_called_once_with(
                        window.get_screen(), expected
                    )
                    window.fullscreen.assert_not_called()

    def test_shared_and_exclusive_viewers_both_accept_input(self):
        for shared in (False, True):
            display = Mock()
            configure_display(display, shared)
            display.set_read_only.assert_called_once_with(False)
            display.set_shared_flag.assert_called_once_with(shared)
            display.set_can_focus.assert_called_once_with(True)
            display.set_focus_on_click.assert_called_once_with(True)
            display.set_keyboard_grab.assert_called_once_with(True)

    def test_decline_focus_until_real_workspace_change(self):
        window = Mock()
        frame = window.get_window.return_value
        frame.get_xid.return_value = 10
        with patch("placement.subprocess.run") as call:
            self.assertEqual(before_mapping(window, 3), "0xa")
            self.assertEqual(call.call_args.args[0][-2:], ["_NET_WM_DESKTOP", "3"])
        window.set_accept_focus.assert_called_once_with(False)
        frame.set_user_time.assert_called_once_with(0)
        window.connect_after.call_args.args[1]()
        frame.move_to_desktop.assert_called_once_with(3)
        frame.get_desktop.side_effect = (0, 3)
        self.assertTrue(accept_input(window, 3))
        self.assertFalse(accept_input(window, 3))
        window.set_accept_focus.assert_called_with(True)


class WorkspaceMediaKeyTests(TestCase):
    def test_only_previous_and_next_are_consumed_on_both_edges(self):
        from types import SimpleNamespace
        from placement import install_workspace_media_keys

        display, idle, step = Mock(), Mock(), Mock()
        prev, next_ = 0x1008FF16, 0x1008FF17
        install_workspace_media_keys(display, idle, prev, next_, 3, step=step)
        handlers = dict(call.args for call in display.connect.call_args_list)
        press = handlers["key-press-event"]
        release = handlers["key-release-event"]
        for other in (ord("a"), 0x1008FF14, 0x1008FF11, 0x1008FF13):
            with self.subTest(other=other):
                event = SimpleNamespace(keyval=other)
                self.assertFalse(press(display, event))
                self.assertFalse(release(display, event))
        idle.assert_not_called()
        for key, direction in ((prev, -1), (next_, 1)):
            with self.subTest(key=key):
                event = SimpleNamespace(keyval=key)
                self.assertTrue(press(display, event))
                self.assertTrue(press(display, event))
                self.assertTrue(release(display, event))
                idle.assert_called_once()
                callback, selected = idle.call_args.args
                self.assertEqual(selected, direction)
                self.assertFalse(callback(selected))
                step.assert_called_once_with(3, direction)
                idle.reset_mock()
                step.reset_mock()

    def test_step_uses_adjacent_index_and_current_workspace(self):
        from placement import step_host_workspace

        for direction, target in ((-1, 2), (1, 4)):
            with self.subTest(direction=direction):
                run = Mock()
                run.return_value.stdout = "0 - a\n1 - b\n2 - c\n3 * viewer\n4 - d\n"
                self.assertTrue(step_host_workspace(3, direction, run=run))
                self.assertEqual(run.call_args_list[0].args[0], ["/usr/bin/wmctrl", "-d"])
                self.assertEqual(run.call_args.args[0], ["/usr/bin/wmctrl", "-s", str(target)])
        for state in ("0 * other\n1 - b\n2 - c\n3 - viewer\n4 - d\n",
                      "0 - a\n2 - c\n3 * viewer\n4 - d\n",
                      "0 - a\n1 - b\n2 - c\n3 * viewer\n"):
            with self.subTest(state=state):
                run = Mock()
                run.return_value.stdout = state
                self.assertFalse(step_host_workspace(3, 1, run=run))
                run.assert_called_once()
