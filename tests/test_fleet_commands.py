"""Guest-local mail and power controls. No live IMAP, GUI or power actions."""

import configparser
import contextlib
import io
import json
import shlex
import sys
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/telemetry"))
import mock_fleet as fleet
import mock_llm as llm
import mock_mail as mail
import mock_shutdown as power

BASE = Path(fleet.__file__).resolve().parent


class CommandTests(unittest.TestCase):
    def test_directory_and_help_are_inert(self):
        for prompt in ("..", ".. all"):
            text = llm.turn_request(prompt)[0]["reply"]
            for family in ("mail", "shutdown"):
                self.assertIn(f".{family} list", text)
        for family in fleet.HELP:
            for suffix in ("", " list", " help", " unknown"):
                fixture, _, phase = llm.turn_request("." + family + suffix)
                self.assertEqual(
                    (phase, fixture["reply"]), ("direct", fleet.HELP[family])
                )

    def test_only_explicit_single_line_requests_on_right(self):
        cases = {
            ".mail status": "mail-status",
            ".mail inbox": "mail-inbox",
            ".mail unread": "mail-unread",
            ".mail lifecycle": "mail-lifecycle",
            ".mail latest": "mail-latest",
            ".MAIL\tread 4294967295": "mail-read-4294967295",
            ".shutdown status": "shutdown-check",
            ".shutdown check": "shutdown-check",
            ".shutdown request": "shutdown-request",
        }
        for prompt, key in cases.items():
            with self.subTest(prompt=prompt):
                for role in ("left", "viewer", "host"):
                    with patch.object(llm.socket, "gethostname", return_value=role):
                        self.assertEqual(llm.turn_request(prompt)[2], "direct")
                with patch.object(
                    llm.socket, "gethostname", return_value="right.local"
                ):
                    fixture, tag, phase = llm.turn_request(prompt)
                    self.assertEqual((fixture["id"], phase), (key, "tool"))
                    item = llm.response(fixture, tag, phase)[0]["output"][0]
                    self.assertEqual(item["name"], "exec_command")
                    cmd = shlex.split(json.loads(item["arguments"])["cmd"])
                    self.assertEqual(
                        cmd, [sys.executable, str(BASE / "mock_fleet.py"), key]
                    )
        for prompt in (
            ".mail read 0",
            ".mail read -1",
            ".mail read 01",
            ".mail read 4294967296",
            ".mail read 2; id",
            ".mail read 1 2",
            ".mail read ９",
            ".mail read-1",
            ".mail send",
            ".shutdown now",
            ".shutdown request\n.mail inbox",
            ".shutdown request force",
            ".shutdown request; poweroff",
            ".shutdown confirm",
        ):
            with patch.object(llm.socket, "gethostname", return_value="right"):
                self.assertEqual(llm.turn_request(prompt)[2], "direct", prompt)
        self.assertIsNone(fleet.parse("a message containing .shutdown request"))
        with self.assertRaises(ValueError):
            llm.tool_arguments("shutdown-arbitrary")

    @patch("mock_llm.socket.gethostname", return_value="right")
    def test_receipts_match_call_action_role_and_uid(self, _host):
        for prompt, status, expected in (
            (".mail read 27", "opened 27", "UID 27"),
            (".mail unread", "listed 10", "Opened the list"),
            (".mail inbox", "empty", "No matching"),
            (".mail status", "counts 21 2", "2 unread"),
            (".shutdown check", "busy", "Deferred"),
            (".shutdown request", "confirm", "45 seconds"),
            (".shutdown request", "pending", "already open"),
        ):
            fixture, tag, _ = llm.turn_request(prompt)
            key = fixture["id"]
            receipt = f"STEAN-FLEET {key} right {status}"
            result = {
                "type": "function_call_output",
                "call_id": tag,
                "output": "Output:\n" + receipt,
            }
            items = [{"role": "user", "content": prompt}, result]
            reply, _, phase = llm.turn_request(items)
            self.assertEqual(phase, "reply")
            self.assertIn(expected, reply["reply"])
            result["call_id"] = "other"
            with self.assertRaises(ValueError):
                llm.turn_request(items)
            for bad in (
                receipt + "\nprivate",
                receipt.replace("right", "left"),
                "bogus",
            ):
                self.assertEqual(fleet.result(key, bad), fleet.ERROR)
        for key, forged in (
            ("mail-status", "counts 1 2"),
            ("mail-read-42", "opened 3"),
            ("mail-inbox", "listed 11"),
            ("mail-latest", "listed 1"),
            ("shutdown-check", "confirm"),
            ("shutdown-request", "clear"),
            ("shutdown-request", "powered-off"),
        ):
            self.assertEqual(
                fleet.result(key, f"STEAN-FLEET {key} right {forged}"), fleet.ERROR
            )

    def test_only_valid_receipts_reach_tool_stdout(self):
        with (
            patch.object(fleet.os, "umask"),
            patch.object(power, "guest"),
            patch.object(power, "check", return_value="clear"),
            patch.object(fleet.mock_display, "desktop_request") as desktop,
        ):
            for key, state, expected in (
                ("mail-read-2", "opened 2", "opened 2"),
                ("mail-read-2", "opened 3", "unavailable"),
                ("mail-inbox", "listed 1\nprivate text", "unavailable"),
                ("shutdown-request", "confirm", "confirm"),
                ("shutdown-request", "confirm\nprivate text", "unavailable"),
            ):
                desktop.return_value = state
                with (
                    self.subTest(state=state),
                    contextlib.redirect_stdout(io.StringIO()) as output,
                ):
                    fleet.main([key])
                    self.assertEqual(
                        output.getvalue(), f"STEAN-FLEET {key} right {expected}\n"
                    )

    def test_command_execution_and_unavailable_account(self):
        with (
            patch.object(power, "guest", return_value="test-right"),
            patch.object(mail, "counts", return_value=(7, 1)),
            patch.object(power, "check", return_value="busy") as check,
            patch.object(
                fleet.mock_display, "desktop_request", return_value="opened 2"
            ) as desktop,
        ):
            self.assertEqual(fleet.execute("mail-status"), "counts 7 1")
            self.assertEqual(fleet.execute("shutdown-request"), "busy")
            self.assertEqual(fleet.execute("shutdown-check"), "busy")
            desktop.assert_not_called()
            check.return_value = "auth"
            desktop.return_value = "confirm"
            self.assertEqual(fleet.execute("shutdown-request"), "confirm")
            desktop.assert_called_once_with(
                "shutdown-request", BASE / "mock_fleet.py", timeout=15
            )
            desktop.return_value = "opened 2"
            self.assertEqual(fleet.execute("mail-read-2"), "opened 2")
            with self.assertRaises(ValueError):
                fleet.execute("mail-send")
        with (
            patch.object(power, "guest", side_effect=configparser.Error("sensitive")),
            patch.object(fleet.os, "umask"),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            fleet.main(["mail-status"])
            self.assertEqual(
                output.getvalue(), "STEAN-FLEET mail-status right unavailable\n"
            )
            self.assertIn(
                "unavailable", fleet.result("mail-status", output.getvalue().strip())
            )
            self.assertIn(
                "unavailable",
                fleet.result(
                    "shutdown-check", "STEAN-FLEET shutdown-check right unavailable"
                ),
            )

    def test_terminal_boundary_and_no_body_in_receipts(self):
        ticket = "a" * 32
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(fleet.mock_display, "runtime", return_value=Path(work)),
            patch.object(fleet.os, "umask"),
            patch.object(power, "guest"),
            patch.object(fleet.os, "execv") as launch,
            patch.object(
                mail, "read", return_value=("opened 3", "private text")
            ) as read,
            patch.object(fleet.subprocess, "Popen") as spawn,
            patch.object(fleet.sys, "stdin") as stdin,
            patch.object(fleet.sys, "stdout") as stdout,
        ):
            for args in (
                [],
                ["--launch", "mail-status", ticket],
                ["--console", "mail-inbox", "../../bad"],
            ):
                with self.assertRaises(SystemExit):
                    fleet.main(args)
            fleet.main(["--launch", "mail-read-3", ticket])
            self.assertEqual(launch.call_args.args[0], "/usr/bin/xfce4-terminal")
            self.assertEqual(
                launch.call_args.args[1][-3:], ["--console", "mail-read-3", ticket]
            )
            read.assert_not_called()
            stdin.isatty.return_value = False
            with self.assertRaises(SystemExit):
                fleet.main(["--console", "mail-read-3", ticket])
            stdin.isatty.return_value = stdout.isatty.return_value = True
            fleet.main(["--console", "mail-read-3", ticket])
            self.assertEqual((Path(work) / ticket).read_text(), "opened 3")
            self.assertNotIn("private text", str(spawn.call_args))
            self.assertEqual(spawn.call_args.kwargs["env"]["LESSSECURE"], "1")
            spawn.return_value.__enter__.return_value.communicate.assert_called_once_with(
                "private text\n"
            )
            read.return_value = ("empty", "")
            fleet.console("mail-inbox", ticket)
            self.assertEqual((Path(work) / ticket).read_text(), "empty")
            read.return_value = ("empty\nprivate text", "")
            fleet.console("mail-inbox", ticket)
            self.assertEqual((Path(work) / ticket).read_text(), "unavailable")
            (Path(work) / ticket).unlink()
            read.side_effect = OSError("private")
            fleet.console("mail-latest", ticket)
            self.assertEqual((Path(work) / ticket).read_text(), "unavailable")
            with patch.object(power, "confirm") as confirm:
                fleet.console("shutdown-request", ticket)
                confirm.assert_called_once()
                with patch.object(fleet.fcntl, "flock", side_effect=BlockingIOError):
                    fleet.console("shutdown-request", ticket)
                self.assertEqual((Path(work) / ticket).read_text(), "pending")
                confirm.assert_called_once()


def message(uid, raw, size=None):
    meta = f"1 (UID {uid} RFC822.SIZE {size if size is not None else len(raw)} BODY[]<0> {{{len(raw)}}}"
    return "OK", [(meta.encode(), raw), b")"]


class InboxTests(unittest.TestCase):
    def test_verified_transport_private_account_only(self):
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(mail.ssl, "create_default_context") as context,
            patch.object(mail.imaplib, "IMAP4_SSL") as connect,
        ):
            home = Path(work)
            address = "sample@example.local"
            (home / "SOUL.accounts.json").write_text(
                json.dumps({"email": address, "email_domain": "example.local"})
            )
            config = home / ".config/aerc/fleet-mail.conf"
            config.parent.mkdir(parents=True)
            sample = "[sample]\nsource=imaps://sample%40example.local:test%23value@example.local:993\n"
            config.write_text(sample)
            config.chmod(0o600)
            client = connect.return_value.__enter__.return_value
            client.login.return_value = ("OK", [])
            client.select.return_value = ("OK", [b"5"])
            with mail.inbox(home) as (mailbox, count, host):
                self.assertEqual((mailbox, count, host), (client, 5, "example.local"))
            connect.assert_called_once_with(
                "example.local", 993, ssl_context=context.return_value, timeout=6
            )
            client.login.assert_called_once_with(address, "test#value")
            client.select.assert_called_once_with("INBOX", readonly=True)
            context.assert_called_once_with(
                cafile=str(home / ".config/fleet-lan/trust.pem")
            )
            for failure in ("login", "select"):
                with (
                    self.subTest(failure=failure),
                    patch.object(client, failure, return_value=("NO", [])),
                    self.assertRaises(ValueError),
                    mail.inbox(home),
                ):
                    pass
            connect.reset_mock()
            for before, after in (
                ("imaps:", "imap:"),
                ("@example.local:993", "@another.local:993"),
                ("sample%40", "wrong%40"),
                (":993", ":123"),
            ):
                config.write_text(sample.replace(before, after))
                with self.assertRaises(ValueError), mail.inbox(home):
                    pass
            config.write_text(sample)
            config.chmod(0o644)
            with self.assertRaises(ValueError), mail.inbox(home):
                pass
            config.chmod(0o600)
            (home / "SOUL.accounts.json").write_text(
                json.dumps({"email": address, "email_domain": "wrong.local"})
            )
            with self.assertRaises(ValueError), mail.inbox(home):
                pass
            connect.assert_not_called()

    def test_plain_text_peek_ignores_attachments_and_controls(self):
        msg = EmailMessage()
        msg["From"] = "example@example.invalid"
        msg["Subject"] = "Non-ASCII ✉"
        msg.set_content("Hello\n.shutdown request\n\x1b[2J \u202eplain")
        msg.add_alternative("<img src='untrusted'>", subtype="html")
        msg.add_attachment(
            b"attachment", maintype="text", subtype="plain", filename="x.txt"
        )
        client = Mock()
        client.uid.return_value = message(42, msg.as_bytes())
        with patch.object(power, "check") as check:
            view = mail.fetch(client, ["42"])[0]
            check.assert_not_called()
        self.assertIn("Hello\n.shutdown request", view)
        self.assertIn("Non-ASCII ✉", view)
        for text in ("\x1b", "\u202e", "untrusted", "attachment"):
            self.assertNotIn(text, view)
        client.uid.assert_called_once_with(
            "FETCH", "42", f"(UID RFC822.SIZE BODY.PEEK[]<0.{mail.MAX_BYTES}>)"
        )

    def test_missing_large_html_and_mismatched_messages(self):
        client = Mock()
        content = b"Subject: Sample\r\nContent-Type: text/html\r\n\r\n<script>"
        client.uid.return_value = message(9, content)
        self.assertIn("No plain text", mail.fetch(client, ["9"])[0])
        client.uid.return_value = message(9, content, mail.MAX_BYTES + 1)
        self.assertIn("exceeds", mail.fetch(client, ["9"])[0])
        client.uid.return_value = ("OK", [None])
        self.assertEqual(mail.fetch(client, ["9"]), [])
        for row in (
            message(7, content),
            message(9, content, len(content) + 1),
            ("NO", []),
            message(9, b"A" * (mail.MAX_BYTES + 1)),
        ):
            client.uid.return_value = row
            with self.assertRaises(ValueError):
                mail.fetch(client, ["9"])
        with self.assertRaises(ValueError):
            mail.fetch(client, ["*"])

    def test_batch_rejects_duplicate_unexpected_and_excess_uids(self):
        client = Mock()
        row = message("2", b"Subject: Example")[1]
        client.uid.return_value = ("OK", row + row)
        for ids in (["2", "1"], ["3"], ["1"] * 11):
            with self.assertRaises(ValueError):
                mail.fetch(client, ids, header=True)
        with self.assertRaises(ValueError):
            mail.fetch(client, ["1", "2"])
        client.uid.return_value = ("OK", row)
        self.assertEqual(len(mail.fetch(client, ["2", "1"], header=True)), 1)

    def test_folder_selection_and_bounded_results(self):
        def respond(action, *args):
            if action == "SEARCH":
                return "OK", [b"2 8 1 5 10 11 12 23 7 4 3 9"]
            self.assertEqual(action, "FETCH")
            # Servers can return results in ascending UID order.
            rows = []
            for uid in reversed(args[0].split(",")):
                rows.extend(message(uid, b"Subject: Example\r\n\r\nnotice")[1])
            return "OK", rows

        client = Mock()
        client.uid.side_effect = respond
        with patch.object(
            mail,
            "inbox",
            side_effect=lambda: contextlib.nullcontext((client, 12, "example.local")),
        ):
            with self.assertRaises(ValueError):
                mail.read("delete")
            self.assertEqual(mail.counts(), (12, 12))
            self.assertEqual(mail.read("lifecycle")[0], "opened 23")
            self.assertIn(
                call(
                    "SEARCH", None, "HEADER", "List-ID", '"<lifecycle.example.local>"'
                ),
                client.uid.call_args_list,
            )
            self.assertEqual(mail.read("latest")[0], "opened 23")
            self.assertEqual(mail.read("read-3")[0], "opened 3")
            for action, criteria in (("inbox", "ALL"), ("unread", "UNSEEN")):
                client.uid.reset_mock()
                state, text = mail.read(action)
                self.assertEqual(state, "listed 10")
                self.assertEqual(
                    client.uid.call_args_list[0], call("SEARCH", None, criteria)
                )
                self.assertEqual(client.uid.call_count, 2)
                self.assertEqual(
                    client.uid.call_args.args[1], "23,12,11,10,9,8,7,5,4,3"
                )
                self.assertLess(text.index("UID 23 "), text.index("UID 3 "))
                self.assertIn("BODY.PEEK[HEADER.FIELDS", client.uid.call_args.args[-1])
                self.assertNotIn("notice", text)
            client.uid.side_effect = None
            client.uid.return_value = ("OK", [b""])
            self.assertEqual(mail.read("latest"), ("empty", ""))
            for response in (("NO", []), ("OK", [b"1 *"])):
                client.uid.return_value = response
                with self.assertRaises(ValueError):
                    mail.read("unread")


class PowerTests(unittest.TestCase):
    def test_local_query_uses_a_bounded_predictable_environment(self):
        with patch.object(
            power.subprocess, "check_output", return_value=" kvm\n"
        ) as run:
            self.assertEqual(power.query("/usr/bin/systemd-detect-virt", "--vm"), "kvm")
            run.assert_called_once_with(
                ("/usr/bin/systemd-detect-virt", "--vm"),
                timeout=4,
                text=True,
                stderr=power.subprocess.DEVNULL,
                env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
            )

    def test_guest_identity_checks_account_vm_and_parent(self):
        soul = {
            "host_id": "demo-right",
            "host": {"hostname": "right", "parent_host_id": "demo"},
        }
        with (
            patch.object(power.socket, "gethostname", return_value="right") as hostname,
            patch.object(
                power.pwd, "getpwuid", return_value=Mock(pw_name="operator")
            ) as user,
            patch.object(Path, "is_file", return_value=True) as marker,
            patch.object(
                Path, "read_bytes", side_effect=lambda: json.dumps(soul).encode()
            ),
            patch.object(power, "query", return_value="kvm") as virt,
        ):
            self.assertEqual(power.guest(), "demo-right")
            for mock, bad in (
                (hostname, "left"),
                (user, Mock(pw_name="root")),
                (marker, False),
                (virt, "none"),
            ):
                original = mock.return_value
                mock.return_value = bad
                with self.assertRaises(ValueError):
                    power.guest()
                mock.return_value = original
            soul["host_id"] = "demo"
            with self.assertRaises(ValueError):
                power.guest()

    def test_heavy_work_or_missing_snapshot_defers(self):
        self.assertFalse(power.busy("900 1.3 k3s-server\n 12 32.0 test", 0.4, 2))
        for rows, load, cpus in (
            ("1 0.0 blender", 0, 2),
            ("1 0.1 ffmpeg", 0, 2),
            ("140 25.0 worker", 0, 2),
            ("120 20.0 job\n140 20.0 job\n180 20.0 job", 0, 1),
            ("1 0.1 x", 1.7, 2),
            ("", 0, 2),
            ("12 0.0 x", 0, None),
        ):
            with self.subTest(rows=rows):
                self.assertTrue(power.busy(rows, load, cpus))

    @patch.object(power, "guest", return_value="demo-right")
    @patch.object(power.os, "getloadavg", return_value=(0.3, 0.4, 0.5))
    @patch.object(power.os, "cpu_count", return_value=2)
    def test_inhibitors_load_and_login_policy(self, *_):
        with patch.object(power, "query") as query:
            for mode in ("block", "block-weak"):
                query.side_effect = [
                    json.dumps([{"what": "sleep:shutdown", "mode": mode}])
                ]
                self.assertEqual(power.check(), "inhibited")
            query.side_effect = ["[]", "100 5.3 blender"]
            self.assertEqual(power.check(), "busy")
            for response, state in (
                ('s "yes"', "clear"),
                ('s "challenge"', "auth"),
                ('s "no"', "denied"),
                ("unexpected", "denied"),
            ):
                query.side_effect = [
                    '[{"what":"shutdown","mode":"delay"}]',
                    "123 1.7 normal",
                    response,
                ]
                self.assertEqual(power.check(), state)
                self.assertEqual(query.call_args.args[-1], "CanPowerOff")
            query.side_effect = ["{}"]
            with self.assertRaises(TypeError):
                power.check()

    def test_poweroff_requires_exact_interactive_guest_confirmation_and_recheck(self):
        target = "demo-right"
        right_line = "POWER OFF demo-right\n"
        for typed, ready, states, expected in (
            ("", True, ["clear"], False),
            ("\n", True, ["auth"], False),
            (right_line.rstrip(), True, ["clear"], False),
            ("POWER OFF other-right\n", True, ["clear"], False),
            (right_line, False, ["clear"], False),
            (right_line, True, ["inhibited"], False),
            (right_line, True, ["clear", "busy"], False),
            (right_line, True, ["auth", "denied"], False),
            (right_line, True, ["auth", "auth"], True),
            (right_line, True, ["clear", "clear"], True),
        ):
            with (
                self.subTest(typed=typed, states=states),
                patch.object(power, "guest", return_value=target),
                patch.object(power, "check", side_effect=states),
                patch.object(
                    power.subprocess,
                    "run",
                    return_value=Mock(returncode=int(states[-1] == "auth")),
                ) as run,
                patch.object(power.sys, "stdin") as stdin,
                patch.object(power.sys, "stdout") as stdout,
                patch.object(power.termios, "tcflush") as flush,
                patch.object(power.time, "monotonic", return_value=100),
                patch.object(power.os, "read", return_value=typed.encode()) as read,
                patch.object(
                    power.select,
                    "select",
                    return_value=([stdin] if ready else [], [], []),
                ) as wait,
            ):
                stdin.isatty.return_value = stdout.isatty.return_value = True
                stdin.fileno.return_value = 12
                ack = Mock()
                order = Mock()
                order.attach_mock(stdout.flush, "prompt")
                order.attach_mock(flush, "discard")
                order.attach_mock(ack, "ack")
                power.confirm(ack)
                if states[0] in power.READY:
                    order.assert_has_calls(
                        [
                            call.prompt(),
                            call.discard(12, power.termios.TCIFLUSH),
                            call.ack("confirm"),
                        ]
                    )
                    flush.assert_called_once_with(12, power.termios.TCIFLUSH)
                    ack.assert_called_once_with("confirm")
                    wait.assert_called_once_with([stdin], [], [], 45)
                    if ready:
                        read.assert_called_once_with(12, len(right_line))
                    else:
                        read.assert_not_called()
                else:
                    flush.assert_not_called()
                    ack.assert_called_once_with(states[0])
                    wait.assert_not_called()
                if expected:
                    run.assert_called_once_with(
                        ["/usr/bin/systemctl", "--check-inhibitors=yes", "poweroff"],
                        check=False,
                    )
                else:
                    run.assert_not_called()
        with patch.object(power.sys, "stdin") as stdin:
            stdin.isatty.return_value = False
            with self.assertRaises(ValueError):
                power.confirm(Mock())

    def test_confirmation_deadline_includes_receipt_and_terminal_read(self):
        with (
            patch.object(power, "guest", return_value="demo-right"),
            patch.object(power, "check", return_value="clear") as check,
            patch.object(power.subprocess, "run") as run,
            patch.object(power.sys, "stdin") as stdin,
            patch.object(power.sys, "stdout"),
            patch.object(power.termios, "tcflush"),
            patch.object(power.time, "monotonic", side_effect=[100, 102, 146]),
            patch.object(
                power.select, "select", return_value=([stdin], [], [])
            ) as wait,
            patch.object(power.os, "read", return_value=b"POWER OFF demo-right\n"),
        ):
            power.confirm(Mock())
            wait.assert_called_once_with([stdin], [], [], 43)
            check.assert_called_once()
            run.assert_not_called()

    def test_unknown_system_state_never_starts_confirmation(self):
        with (
            patch.object(power, "check", side_effect=OSError("private diagnostic")),
            patch.object(fleet.mock_display, "desktop_request") as desktop,
            patch.object(fleet.os, "umask"),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            fleet.main(["shutdown-request"])
            desktop.assert_not_called()
            self.assertEqual(
                output.getvalue(), "STEAN-FLEET shutdown-request right unavailable\n"
            )
