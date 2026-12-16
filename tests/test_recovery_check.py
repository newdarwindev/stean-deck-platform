"""The recovery gate must leave unrecognized applications and logins alone."""

import unittest
from unittest.mock import Mock, patch
import recovery_check as gate
import recovery_viewer as viewer


class RecoveryCheck(unittest.TestCase):
    def test_busy_seat_and_changed_window_are_left_alone(self):
        with patch.object(gate.subprocess, "check_output", return_value="3"):
            with self.assertRaisesRegex(RuntimeError, "Switch away"):
                gate.unattended(3)
        with patch.object(viewer, "read", return_value="lightdm") as read:
            with self.assertRaisesRegex(RuntimeError, "non-automatic"):
                viewer.relogin()
        self.assertFalse(
            any(c.args[0] == "xfce4-session-logout" for c in read.call_args_list)
        )

    def test_unknown_client_never_gets_a_signal(self):
        with (
            patch.object(viewer.os, "pidfd_open", create=True, return_value=1025),
            patch.object(viewer.os, "close") as close,
            patch.object(viewer.signal, "pidfd_send_signal", create=True) as send,
            patch.object(viewer, "Path") as path,
        ):
            path.return_value.stat.return_value.st_uid = viewer.os.getuid()
            path.return_value.__truediv__.return_value.read_text.return_value = "ssh"
            path.return_value.__truediv__.return_value.read_bytes.return_value = (
                b"ssh\0unrelated\0"
            )
            with self.assertRaisesRegex(RuntimeError, "identity"):
                viewer.terminate(1026, "ssh", "rdp-left")
            send.assert_not_called()
            close.assert_called_once_with(1025)

    def test_refuse_second_pty_and_ambiguous_xorg(self):
        guest = Mock(return_value="100 120 24 98\n101 98 24 98")
        with self.assertRaisesRegex(RuntimeError, "standalone"):
            gate.standalone(guest)
        guest.return_value = "101\n102\n$0 @0 %0 3"
        with self.assertRaisesRegex(RuntimeError, "Expected one"):
            gate.shell_ids(guest)

    def test_stale_live_claim_is_not_recovery(self):
        def panes(phase):
            return {"left": ("%0", 412, phase, "0"), "right": ("%1", 413, "live", "0")}

        with (
            patch.object(
                viewer,
                "panes",
                side_effect=[panes(p) for p in ("live", "offline", "live", "back")],
            ),
            patch.object(
                viewer,
                "child",
                side_effect=lambda wrapper, _: 11 if wrapper == 413 else next(ids),
            ),
            patch.object(viewer, "terminate") as terminate,
            patch.object(viewer.time, "sleep"),
        ):
            ids = iter([12, 13])
            with self.assertRaisesRegex(RuntimeError, "fresh sample"):
                viewer.transport("left")
            terminate.assert_called_once_with(12, "ssh", "rdp-left")
