"""Run the Workbench without a display or access to an operator's real tmux server."""

from concurrent.futures import Future
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "modules/desktop"
sys.path[:0] = [
    str(DESKTOP / "viewer"),
    str(DESKTOP / "target"),
    str(ROOT / "platform"),
]
import header
from tones import SURFACE
import metrics
import rdp
import terminal
import workbench_monitor as monitor

SPEC = importlib.util.spec_from_file_location(
    "host_capacity", ROOT / "platform/capacity.py"
)
capacity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capacity)

DATA = dict(
    cpu=19,
    memory=81,
    availableMiB=966,
    totalMiB=5000,
    usedMiB=4034,
    disk=45,
    freeGiB=42,
    temperature=None,
    node=True,
    pods=[2, 2],
    langfuse=True,
)
PAIR = {
    "LEFT_CERT_SHA256": ":".join(["a1"] * 32),
    "RIGHT_CERT_SHA256": ":".join(["f2"] * 32),
    "LEFT_RDP_USER": "operator",
    "RIGHT_RDP_USER": "operator",
    "RIGHT_RDP_HOST": "right",
}


def plain(value):
    return re.sub(r"#\[[^]]*\]", "", value)


class WorkbenchTests(unittest.TestCase):
    def test_width_budget_and_title_priority(self):
        title = "Codex · Investigate the pending changes"
        for cols in (22, 30, 44, 65, 76, 93, 122, 160, 216):
            for app in ("", title, "東京 · 運用状況"):
                line = plain(header.heading("right", cols, DATA, 7, 0, app))
                self.assertIn("RIGHT", line)
                self.assertIn("live", line)
                self.assertLessEqual(header.width(line), cols - 6, line)
                if cols >= 68:
                    self.assertIn(app, line)
            line = plain(
                header.footer(
                    cols, {"left": DATA, "right": DATA}, {"left": True, "right": True}
                )
            )
            self.assertLessEqual(header.width(line), cols)
        wide = plain(header.heading("left", 170, DATA, 2, 0))
        for value in (
            "CPU 19%",
            "RAM 3.9/4.9G",
            "966M avail",
            "DISK 45%",
            "42G free",
            "TEMP –",
        ):
            self.assertIn(value, wide)
        self.assertNotIn(
            "GPU 0%",
            plain(header.footer(180, {"right": DATA}, {"right": True, "left": False})),
        )

    def test_title_is_not_a_tmux_directive_or_an_identity(self):
        self.assertEqual(header.application("operator@left", "left"), "")
        self.assertEqual(
            header.application("Codex • Fix rendering | operator", "right"),
            "Codex • Fix rendering",
        )
        self.assertNotIn("#", header.application("\x1b#[hidden] #{pane_id}", "left"))
        self.assertNotIn("\n", header.application("a\nb", "left"))
        self.assertEqual(header.width("木a"), 3)

    def test_state_ages_and_thresholds(self):
        for args, value in [
            ((None,), ("pending", header.DIM)),
            ((None, True, True), ("retry", header.GOLD)),
            ((2,), ("live", header.GREEN)),
            ((15,), ("stale", header.GOLD)),
            ((35,), ("stale", header.RED)),
            ((0, False), ("offline", header.RED)),
            ((3, True, False, True), ("back", header.GREEN)),
        ]:
            self.assertEqual(header.phase(*args), value)
        self.assertEqual(
            [header.severity(v) for v in (None, 79, 80, 94, 95)],
            [header.DIM, header.TEXT, header.GOLD, header.GOLD, header.RED],
        )
        self.assertNotEqual(
            header.heading("left", 90, None, None, 0, polling=True),
            header.heading("left", 90, None, None, 1, polling=True),
        )

    def test_failed_poll_keeps_last_good_and_recovery_does_not_duplicate(self):
        state = monitor.Poll()
        pool = Mock()

        def future(value=None):
            item = Future()
            if value is None:
                item.set_exception(TimeoutError())
            else:
                item.set_result(value)
            return item

        pool.submit.side_effect = [future(DATA), future(), future(DATA)]
        state.tick("left", 1, pool, True)
        state.tick("left", 2, pool, True)
        state.tick("left", 11, pool, True)
        state.tick("left", 12, pool, True)
        self.assertTrue(state.failed)
        self.assertEqual(state.age(12), 10)
        self.assertEqual(state.sample, DATA)
        state.tick("left", 13, pool, False)
        state.tick("left", 14, pool, True)
        state.tick("left", 15, pool, True)
        state.tick("left", 16, pool, True)
        self.assertGreater(state.recovered_until, 16)
        self.assertEqual(state.sequence, 2)
        self.assertEqual(pool.submit.call_count, 3)

    def test_reconnected_header_needs_a_new_sample_from_the_new_transport(self):
        inflight, failure, good = Future(), Future(), Future()
        inflight.set_running_or_notify_cancel()
        failure.set_exception(TimeoutError())
        good.set_result(DATA)
        state = monitor.Poll(
            sample=DATA, future=inflight, checked=1, recovered_until=15
        )
        pool = Mock()
        pool.submit.side_effect = [failure, good, Future()]

        def tick(now, connected=True):
            state.tick("right", now, pool, connected)
            return header.phase(
                state.age(now), connected, state.failed, now < state.recovered_until
            )[0]

        self.assertEqual(tick(3, False), "offline")
        inflight.set_result(DATA)
        self.assertEqual(tick(6, False), "offline")
        pool.submit.assert_not_called()
        self.assertEqual(tick(7), "pending")
        self.assertIsNone(state.sample)
        self.assertEqual(tick(8), "retry")
        self.assertEqual(tick(11), "retry")
        pool.submit.assert_called_once_with(monitor.fetch, "right")
        self.assertEqual(tick(12), "retry")
        self.assertEqual(tick(13), "back")
        self.assertEqual(tick(23), "live")
        self.assertEqual(pool.submit.call_count, 3)
        self.assertEqual(state.sequence, 1)

    def test_cpu_interval_excludes_artificial_probe_spike(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                metrics,
                "counters",
                side_effect=[
                    (100, 30),
                    (200, 112),
                    (1100, 900),
                    (1200, 920),
                    (9200, 3000),
                    (9300, 3100),
                ],
            ),
            patch("metrics.time.sleep") as sleep,
        ):
            path = Path(tmp)
            self.assertEqual(metrics.interval_cpu(path, 1), 18)
            self.assertEqual(metrics.interval_cpu(path, 11), 13)
            metrics.interval_cpu(path, 12)
            self.assertEqual(
                json.loads((path / "stean-workbench-cpu.json").read_text()),
                [11, 1100, 900],
            )
            self.assertEqual(metrics.interval_cpu(path, 100), 0)
            self.assertEqual(sleep.call_count, 2)
            self.assertEqual(
                (path / "stean-workbench-cpu.json").stat().st_mode & 0o077, 0
            )

    def test_title_icon_hues_and_lima_options(self):
        view = plain(header.heading("left", 105, DATA, 3, 0, "Codex · Activity"))
        self.assertIn("operator@LEFT", view)
        self.assertIn("✦ Codex · Activity", view)
        self.assertIn("⚙", view)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "remote-workspace.sh").write_text(
                "tmux set-window-option -t remote-ssh:Hosts window-size latest\ntmux set-window-option -t remote-ssh:Hosts other ignored\n"
            )
            (path / "remote-pane-metrics.sh").write_text(
                "⚙️*) color='#abc123' ;;\nframes=(1 2 3 4)"
            )
            self.assertEqual(header.window_style(path)["window-size"], "latest")
            self.assertNotIn("other", header.window_style(path))
            colors, icons = header.palette(path)
            self.assertEqual((colors["⚙"], icons), ("#abc123", "1234"))

    def test_mismatched_ssh_identity_is_never_displayed(self):
        with patch(
            "subprocess.check_output", return_value=json.dumps(dict(DATA, role="left"))
        ):
            with self.assertRaises(ValueError):
                monitor.fetch("right")
            self.assertEqual(monitor.fetch("left")["cpu"], 19)

    def test_physical_metrics_are_scoped_and_expire(self):
        self.assertEqual(metrics.percent((100, 50), (200, 80)), 70)
        self.assertIsNone(metrics.percent((0, 0), (0, 0)))
        gpu = capacity.gpu_values("25, 411, 8192, 60\n")
        with self.assertRaises(ValueError):
            capacity.gpu_values("N/A, N/A, 8192, 0")
        with tempfile.TemporaryDirectory() as temp:
            sample = Path(temp) / "sample.json"
            self.assertIsNone(metrics.temperature(Path(temp)))
            for timestamp, expected in ((31, {"gpu": gpu}), (30, None), (101, None)):
                sample.write_text(
                    json.dumps(dict(checked=timestamp, runtime={"gpu": gpu}))
                )
                with patch("metrics.time.time", return_value=100):
                    self.assertEqual(metrics.host_sample(sample), expected)

    def test_vte_scales_and_respects_manual_bounds(self):
        self.assertLess(
            terminal.font_points(1280, 220), terminal.font_points(1920, 300)
        )
        self.assertLess(
            terminal.font_points(1920, 300), terminal.font_points(2560, 400)
        )
        self.assertEqual(terminal.font_points(1916, 299), 11)
        self.assertEqual(terminal.font_points(1916, 332), 12)
        self.assertEqual(terminal.font_points(1400, 200, -99), 8)
        self.assertEqual(terminal.font_points(2600, 400, 99), 20)

    def test_pinned_left_and_right_geometry_and_isolation(self):
        for w, h in (
            (1280, 800),
            (1365, 769),
            (1920, 1080),
            (1920, 1200),
            (2560, 1600),
        ):
            for role, expected in [
                ("left", "127.0.0.1:13389"),
                ("right", "right:3389"),
            ]:
                options = rdp.client(role, PAIR, w, h)
                size = w // 2 if role == "left" else w - w // 2
                self.assertIn(f"/size:{size - 4}x{h * 72 // 100 - 4}", options)
                self.assertIn("/v:" + expected, options)
                self.assertIn("/dynamic-resolution", options)
                self.assertIn("-clipboard", options)
                self.assertIn("/from-stdin:force", options)
                self.assertIn(
                    "/cert:fingerprint:sha256:" + PAIR[role.upper() + "_CERT_SHA256"],
                    options,
                )
                self.assertFalse(any(arg.startswith("/p:") for arg in options))
        with self.assertRaises(ValueError):
            rdp.client("left", dict(PAIR, LEFT_CERT_SHA256=""), 1280, 800)

    def test_private_segment_limit_and_empty_passphrase(self):
        self.assertLessEqual(rdp.LIMIT, 512 * 1024)
        with (
            patch.object(rdp, "serialized"),
            patch.object(rdp, "locked", return_value=True),
            patch("subprocess.check_output") as lookup,
        ):
            self.assertIsNone(rdp.password("left"))
            lookup.assert_not_called()
        with (
            patch.object(rdp, "serialized"),
            patch.object(rdp, "locked", return_value=False),
            patch("subprocess.check_output", return_value=b"\n"),
        ):
            self.assertIsNone(rdp.password("right"))

    @unittest.skipUnless(shutil.which("tmux"), "tmux socket unavailable")
    def test_isolated_tmux_repeated_setup_and_pane_repair(self):
        with tempfile.TemporaryDirectory() as temp:
            socket = str(Path(temp) / "tmux")

            def tmux(*args):
                return subprocess.check_output(
                    ["tmux", "-S", socket, "-f", "/dev/null", *args],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=4,
                ).rstrip("\n")

            with (
                patch.object(monitor, "tmux", tmux),
                patch.object(monitor, "WRAPPER", "sleep 60 #"),
            ):
                try:
                    monitor.setup()
                    first = monitor.panes()
                    monitor.setup()
                    panes = monitor.panes()
                    self.assertEqual([p[0] for p in panes], [p[0] for p in first])
                    self.assertEqual([p[4] for p in panes], ["left", "right"])
                    for row in panes:
                        self.assertIn(
                            SURFACE[row[4]], tmux("select-pane", "-t", row[0], "-g")
                        )
                    tmux("kill-pane", "-t", panes[0][0])
                    monitor.setup()
                    self.assertEqual(monitor.panes()[1][0], panes[1][0])
                    self.assertEqual([p[4] for p in monitor.panes()], ["left", "right"])
                finally:
                    subprocess.run(
                        ["tmux", "-S", socket, "kill-server"], stderr=subprocess.DEVNULL
                    )
