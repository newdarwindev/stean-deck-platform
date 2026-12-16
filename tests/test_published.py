"""Published site commands select a managed guest, never a host display."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1] / "modules"
sys.path[:0] = [str(BASE / "desktop"), str(BASE / "telemetry")]
import mock_sites
from mock_sources import entries
from mock_llm import turn_request
from media import playback


class Published(unittest.TestCase):
    def test_aliases_and_home_pages(self):
        for role in ("left", "right"):
            with patch("mock_llm.socket.gethostname", return_value=role):
                for cmd in ("mlab", "mlabs", "spindle"):
                    key = "spindle" if cmd == "spindle" else "mlabs"
                    item, _, phase = turn_request("." + cmd)
                    self.assertEqual(phase, "tool")
                    self.assertEqual(item["display"], key + "-home")
                    self.assertIn(
                        "." + key + " home",
                        turn_request("." + cmd + " list")[0]["reply"],
                    )
                    self.assertEqual(
                        turn_request("." + cmd + " details")[0]["display"],
                        key + "-details",
                    )
        with patch("mock_llm.socket.gethostname", return_value="strix"):
            for cmd in (".spindle", ".mlabs"):
                self.assertIn("matching guest", turn_request(cmd)[0]["reply"])

    def test_host_uses_only_a_loopback_ssh_route_to_github_pages(self):
        def stub(number, cmd):
            self.assertEqual(number, 32212)
            return ["ssh", "-T", "deck@127.0.0.1", cmd]

        for family in mock_sites.SITES:
            known = set()
            for name, item in entries(family).items():
                self.assertNotIn(item["body"], known)
                known.add(item["body"])
                argv = playback.pages_command(
                    stub, 32212, family + "-" + name, "2" * 32, 41000
                )
                self.assertEqual(
                    argv[:3],
                    ["ssh", "-R", "127.0.0.1:41000:newdarwindev.github.io:443"],
                )
                self.assertIn("ExitOnForwardFailure=yes", argv)
                self.assertNotRegex(" ".join(argv), "surf|xdg-open|DISPLAY")
                self.assertIn("operator python3", argv[-1])
                self.assertIn("mock_sites.py --visit " + family + "-" + name, argv[-1])
        for bad in (
            "dash-home",
            "mlabs-..",
            "spindle-unknown",
            "spindle-home;uname",
            "mlabs-https://example.org",
            42,
            [],
        ):
            with self.assertRaises(ValueError):
                playback.pages_command(stub, 32212, bad, "a" * 32, 40201)
        for args in (("a", 40201), ("a" * 32, 443), ("b" * 32, 65000)):
            with self.assertRaises(ValueError):
                playback.pages_command(stub, 32212, "mlabs-home", *args)

    def test_guest_strict_tls_fresh_profile_and_fullscreen(self):
        with (
            TemporaryDirectory() as temp,
            patch.object(mock_sites.subprocess, "Popen") as launch,
        ):
            url = mock_sites.address("mlabs-workspaces", 45123)
            mock_sites.browser(
                dict(DISPLAY=":10", XAUTHORITY="/home/operator/.Xauthority"),
                Path(temp),
                url,
            )
            cmd = launch.call_args.args[0]
            self.assertEqual(launch.call_args.kwargs["env"]["HOME"], temp)
            self.assertEqual(launch.call_args.kwargs["env"]["DISPLAY"], ":10")
            for flag in ("--die-with-parent", "-F", "-T", "-x", "-d"):
                self.assertIn(flag, cmd)
            self.assertNotIn("-t", cmd)
            self.assertIn("-M", cmd)
            css = Path(cmd[cmd.index("-C") + 1]).read_text()
            self.assertIn("object-fit:contain", css)
            self.assertIn("img:only-child", css)
            self.assertIn("/meeting-lab-demo/assets/", css)
            self.assertEqual(
                cmd[-1],
                "https://newdarwindev.github.io:45123/meeting-lab-demo/index.html?view=terminal#workspaces",
            )

    def test_switching_site_invalidates_the_previous_exit_target(self):
        from tempfile import TemporaryDirectory

        with (
            TemporaryDirectory() as temp,
            patch.object(mock_sites, "local_display", return_value={}),
        ):
            base = Path(temp)
            (base / "pages.window").write_text("777 45000")
            url = mock_sites.address("mlabs-home", 45000)
            good = f'_SURF_URI(UTF8_STRING) = "{url}"\n_STEAN_LAUNCH(UTF8_STRING) = "mlabs-home"\nWM_DELETE_WINDOW'
            for props, family in (
                (good, "spindle"),
                (good.replace("45000", "47000"), "mlabs"),
                (good.replace("_STEAN_LAUNCH", "_UNRELATED"), "mlabs"),
            ):
                with patch.object(mock_sites, "control", return_value=props) as run:
                    self.assertEqual(
                        mock_sites.window_action(family, "exit", base), "absent"
                    )
                    self.assertEqual(run.call_count, 1)
            with patch.object(mock_sites, "control", return_value=good) as run:
                self.assertEqual(
                    mock_sites.window_action("mlabs", "focus", base), "focused"
                )
                self.assertEqual(run.call_args.args[1:], ("wmctrl", "-ia", "777"))
                with patch.object(mock_sites.time, "sleep"):
                    self.assertEqual(
                        mock_sites.window_action("mlabs", "exit", base), "closing"
                    )
                self.assertEqual(run.call_args.args[1:], ("wmctrl", "-ic", "777"))

    def test_reuse_observes_uri_fullscreen_and_tls_before_confirming(self):
        def props(key):
            uri = mock_sites.address(key, 45000)
            return f'_SURF_URI(UTF8_STRING) = "{uri}"\n_NET_WM_STATE(ATOM) = _NET_WM_STATE_FULLSCREEN\n_NET_WM_NAME(UTF8_STRING) = "acgdISm:T | Meeting Lab / Prove the handoff"'

        before, after = props("spindle-home"), props("mlabs-home")
        with patch.object(
            mock_sites, "control", side_effect=[before, "", "", "", before, after, ""]
        ) as proc:
            self.assertEqual(
                mock_sites.navigate({}, "mlabs-home", "111", 45000), "opened"
            )
            self.assertIn("8u", proc.call_args_list[1].args)
        with patch.object(mock_sites, "control", return_value=before):
            with self.assertRaises(ValueError):
                mock_sites.navigate({}, "mlabs-home", "111", 49000)
        for wrong in (
            before,
            after.replace(":T", ":-"),
            after.replace("FULLSCREEN", "ABOVE"),
        ):
            with (
                patch.object(mock_sites, "control", return_value=wrong),
                patch.object(mock_sites.time, "monotonic", side_effect=[1, 2, 20]),
            ):
                self.assertEqual(
                    mock_sites.navigate({}, "mlabs-home", "111", 45000), "failed"
                )
