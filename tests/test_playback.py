"""Bounded output framing, text-only synthesis and explicit playback receipts."""

from contextlib import contextmanager
from hashlib import sha256
import json
import io
import wave
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import MagicMock, patch

BASE = Path(__file__).resolve().parents[1] / "modules"
sys.path[:0] = [str(BASE / "desktop"), str(BASE / "telemetry")]
from media import guest_audio, playback, speech, panel

sys.path.insert(0, str(BASE.parent / "platform"))
import audio_packages
import mock_speech
from mock_llm import turn_request


@contextmanager
def fifo_reply(state, records):
    with TemporaryDirectory() as t:
        folder = Path(t)
        path = folder / "requests"
        os.mkfifo(path, 0o600)
        # Keep a reader open before the writer's nonblocking open.
        stream = os.fdopen(os.open(path, os.O_RDWR), "rb", buffering=0)

        def handle():
            item = json.loads(stream.readline())
            records.append(item)
            guest_audio.reply(f"{item['tag']} {state} 22050 22050".encode(), folder)

        task = threading.Thread(target=handle, daemon=True)
        task.start()
        try:
            yield folder
        finally:
            task.join(2)
            stream.close()


class TestPlayback(unittest.TestCase):
    def test_all_voices_accept_plain_text_not_shell_arguments(self):
        self.assertGreaterEqual(len(speech.VOICES), 30)
        self.assertEqual(
            set(r["engine"] for r in speech.VOICES.values()),
            {"espeak", "flite", "kokoro", "piper", "acestep"},
        )
        raw = "День добрый. $(echo x) <speak>Hi!</speak> '©' 🌙"
        for name in speech.VOICES:
            item, _, phase = turn_request(f".tts {name} {raw}")
            self.assertEqual(phase, "direct")
            self.assertEqual(item["speech"], (name, raw))
            self.assertNotIn(raw, item["id"])
            self.assertTrue(speech.valid(name, raw))
        for value in (" ", "a" * 241, "hi\x00x", "yes\nwho", "This\tis not one line"):
            self.assertFalse(speech.valid("english", value))
            self.assertNotIn("speech", turn_request(".tts english " + value)[0])
        for msg in (".tts english", ".tts list", ".tts unknown foo", ".tts ../.. xyz"):
            self.assertNotIn("speech", turn_request(msg)[0])

    def test_unknown_voice_suggests_names_without_speaking_or_echoing_the_text(self):
        item, _, _ = turn_request(".tts lh do not repeat this")
        self.assertNotIn("speech", item)
        self.assertIn(".tts lj Hello", item["reply"])
        self.assertNotIn("repeat", item["reply"])

    def test_container_is_ephemeral_offline_and_bound_to_approved_weights(self):
        cache = Path("/tmp/stean-test")
        cmd = speech.container(cache, "sha256:" + "1" * 64)
        for flag in (
            "--network=none",
            "--rm",
            "--read-only",
            "--cap-drop=ALL",
            "--pull=never",
            "--memory=1500m",
        ):
            self.assertIn(flag, cmd)
        self.assertIn(
            "type=bind,source=/tmp/stean-test/speech,target=/models,readonly", cmd
        )
        self.assertNotIn("--privileged", cmd)
        self.assertNotIn("-p", cmd)
        with self.assertRaises(ValueError):
            speech.container(cache, "example:latest")
        for pin in speech.MODELS.values():
            self.assertRegex(pin["sha256"], "^[a-f0-9]{64}$")
            self.assertTrue(pin["url"].startswith("https://"))
        self.assertEqual(len(speech.recipe()), 64)
        for key, row in speech.VOICES.items():
            if row["engine"] == "piper":
                self.assertIn(row["voice"] + ".onnx", speech.MODELS)
        with TemporaryDirectory() as temp:
            file = Path(temp) / "net.onnx"
            file.write_bytes(b"preserved")
            with self.assertRaises(ValueError):
                speech.model_cache(
                    Path(temp), file.name, dict(sha256=sha256(b"x").hexdigest())
                )
            self.assertEqual(file.read_bytes(), b"preserved")

    def test_gpu_never_runs_under_pressure_or_claims_unverified_output(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(speech, "image_id", return_value="sha256:" + "a" * 64),
            patch.object(speech.subprocess, "run") as run,
        ):
            with patch.object(speech, "gpu_ready", return_value=False):
                with self.assertRaises(BlockingIOError):
                    speech.synthesize(Path(tmp), 6144, "heart", "Sound")
            run.assert_not_called()
            data = struct.pack(">I", 24000) + b"\x50\x08" * 3000
            run.return_value = MagicMock(stdout=data, stderr=b"CPU only")
            secret = "An argument with spaces"
            with patch.object(speech, "gpu_ready", return_value=True):
                with self.assertRaises(RuntimeError):
                    speech.synthesize(Path(tmp), 6144, "heart", secret)
                run.return_value.stderr = b"CUDA kernels=30 samples=3000 rate=24000"
                self.assertEqual(
                    speech.synthesize(Path(tmp), 6144, "heart", secret),
                    (24000, data[4:]),
                )
                self.assertNotIn(secret, str(run.call_args.args))
                self.assertEqual(
                    json.loads(run.call_args.kwargs["input"])["text"], secret
                )

    def test_music_is_bounded_text_only_and_the_gpu_lock_is_shared(self):
        for choice, steps in (("music", 8), ("music-flex", 12), ("music-sft", 50)):
            entry = speech.VOICES[choice]
            task = speech.compose(entry, "Evening jazz")
            self.assertEqual(task["inference_steps"], steps)
            self.assertEqual(task["duration"], 12)
            self.assertEqual(task["lyrics"], "[Instrumental]")
            self.assertIn(task["synth_model"], speech.MUSIC["models"])
            self.assertEqual(
                task["seed"], speech.compose(entry, "Evening jazz")["seed"]
            )
        with (
            TemporaryDirectory() as temp,
            patch.object(speech, "image_id", return_value="sha256:" + "a" * 64),
            patch.object(speech, "gpu_ready", return_value=True) as ready,
            patch.object(speech.subprocess, "run") as run,
        ):
            cache = Path(temp)
            with (cache / "speech-gpu.lock").open("a") as lock:
                speech.fcntl.flock(lock, speech.fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    speech.synthesize(cache, 6144, "music-flex", "Wait")
            run.assert_not_called()
            payload = io.BytesIO()
            with wave.open(payload, "wb") as output:
                output.setparams((2, 2, 48000, 0, "NONE", "uncompressed"))
                output.writeframes(struct.pack("<hh", 12000, -8500) * 576000)
            model = task["synth_model"]
            run.return_value = MagicMock(stdout=payload.getvalue(), stderr=b"CPU only")
            with self.assertRaises(RuntimeError):
                speech.synthesize(cache, 6144, "music-sft", "violin")
            run.return_value.stderr = ("CUDA0 " + model + "\n").encode()
            with self.assertRaises(RuntimeError):
                speech.synthesize(cache, 6144, "music-flex", "wrong model selected")
            rate, samples = speech.synthesize(cache, 6144, "music-sft", "Warm jazz")
            ready.assert_called_with(6144, True)
            self.assertEqual((rate, len(samples)), (48000, 2304000))
            self.assertEqual(samples[:4] + samples[-4:], bytes(8))
            self.assertEqual(struct.unpack_from("<hh", samples, 48000), (3360, -2380))
            cmd = run.call_args.args[0]
            self.assertNotIn("Warm jazz", str(cmd))
            self.assertEqual(
                json.loads(run.call_args.kwargs["input"])["caption"], "Warm jazz"
            )
            for item in (
                "--network=none",
                "--read-only",
                "--memory=1536m",
                "--memory-swap=1536m",
                "--pull=never",
                "--rm",
                "--cap-drop=ALL",
                f"type=bind,source={cache}/music,target=/models,readonly",
            ):
                self.assertIn(item, cmd)
            with self.assertRaises(RuntimeError):
                speech.instrumental(
                    MagicMock(stderr=run.return_value.stderr, stdout=b""), model
                )

    def test_music_downloads_are_pinned_and_separate_from_voices(self):
        self.assertNotEqual(speech.recipe(), speech.recipe(True))
        self.assertEqual(len(speech.MUSIC["models"]), 5)
        code = (speech.ASSETS / "Music.Dockerfile").read_text()
        for group, entries in speech.MUSIC.items():
            for name, item in entries.items():
                self.assertRegex(item["url"], r"^https://.+/[0-9a-f]{40}(/|$)")
                self.assertRegex(item["sha256"], r"^[a-f0-9]{64}$")
                if group == "sources":
                    self.assertIn(item["sha256"], code)
                else:
                    self.assertGreater(item["size"], 0)
                    self.assertFalse((speech.ASSETS / name).exists())
        for phase in ("DiT", "VAE", "TextEncoder", "CondEncoder", "CUDA0"):
            self.assertIn(phase, code)

    def test_reports_only_the_corresponding_playback(self):
        for state, expected in (
            ("played", "Played on Strix"),
            ("busy", "busy"),
            ("failed", "unavailable"),
            ("silent", "Check mute"),
        ):
            records = []
            with fifo_reply(state, records) as folder:
                msg = mock_speech.request("slt", "Text for speaker", folder, 2)
                self.assertNotIn("Text for speaker", msg)
                self.assertIn(expected, msg)
                self.assertEqual(records[0]["text"], "Text for speaker")
                initial = (folder / "result").read_bytes()
                guest_audio.reply(b"wrong id 1 1", folder)
                self.assertEqual((folder / "result").read_bytes(), initial)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "requests").write_text("preserve")
            self.assertEqual(
                mock_speech.request("slt", "Hello", folder, 0), mock_speech.UNAVAILABLE
            )
            self.assertEqual((folder / "requests").read_text(), "preserve")

    def test_link_never_accepts_arbitrary_commands_or_unframed_data(self):
        for kind, data, ok in [
            (b"A", b"a" * 16, True),
            (b"H", b"", True),
            (b"T", b"{}", True),
            (b"X", b"whoami", False),
            (b"A", b"odd", False),
            (b"T", b"z" * 2049, False),
        ]:
            rd, wr = os.pipe()
            with os.fdopen(rd, "rb", buffering=0) as reader:
                os.write(wr, struct.pack(">cI", kind, len(data)) + data)
                os.close(wr)
                if ok:
                    self.assertEqual(playback.frame(reader), (kind, data))
                else:
                    with self.assertRaises(ValueError):
                        playback.frame(reader)
        with (
            TemporaryDirectory() as tmp,
            patch.object(playback.threading, "Thread") as worker,
        ):
            channel = playback.Stream("left", Path(tmp), 6144, Path(tmp))
            for invalid in (
                b"[]",
                b'{"command":"run"}',
                b'{"voice":"slt","text":"abc","tag":1}',
                b'{"ticket":"fake"}',
            ):
                channel.request(None, invalid)
            worker.assert_not_called()

    def test_one_audio_packet_of_backpressure_for_short_webkit_cues(self):
        flags = guest_audio.fcntl
        if not hasattr(flags, "F_SETPIPE_SZ"):
            with (
                patch.object(flags, "F_SETPIPE_SZ", 1, create=True),
                patch.object(flags, "fcntl", return_value=4096) as f,
            ):
                self.assertEqual(guest_audio.tune_output(11), 4096)
                f.assert_called_once_with(11, 1, 4096)
            return
        r, w = os.pipe()
        try:
            self.assertEqual(guest_audio.tune_output(r), 4096)
            self.assertLess(
                flags.fcntl(r, flags.F_GETPIPE_SZ) / guest_audio.AUDIO, 0.025
            )
            self.assertEqual(os.write(w, bytes(4096)), 4096)
            self.assertEqual(len(os.read(r, 4096)), 4096)
        finally:
            os.close(r)
            os.close(w)

    def test_native_panel_controls_retain_order_and_are_idempotent(self):
        existing = "/plugins/plugin-1 clock\n/plugins/plugin-4 launch\n/plugins/plugin-3 separator\n"
        index, row = panel.layout(existing, ["3", "1"])
        self.assertEqual((index, row), ("5", ["3", "5", "1"]))
        self.assertEqual(
            panel.layout(existing + "/plugins/plugin-5 pulseaudio\n", row), (index, row)
        )
        with self.assertRaises(ValueError):
            panel.layout(existing, ["3", "8"])

    def test_mixer_package_partition_and_hashes(self):
        for role in ("viewer", "left", "right"):
            pins = audio_packages.packages(role)
            self.assertTrue(
                {"pavucontrol.deb", "libtdb1.deb", "libltdl7.deb"}.issubset(pins)
            )
            self.assertEqual("pulseaudio.deb" in pins, role == "viewer")
            self.assertTrue(all(len(p["sha256"]) == 64 for p in pins.values()))
        with self.assertRaises(ValueError):
            audio_packages.packages("kiosk")
        self.assertEqual(
            audio_packages.version("left"), audio_packages.version("right")
        )
        self.assertNotEqual(
            audio_packages.version("left"), audio_packages.version("viewer")
        )

    def test_viewer_only_combines_playback_and_never_requests_fixtures(self):
        conf = dict(
            roles={
                key: dict(ssh=n) for n, key in enumerate(("viewer", "left", "right"))
            }
        )
        link = MagicMock()
        for side in ("left", "right"):
            playback.link_player(link, conf, side, "music", 48000, 2)
            self.assertIn("--player music 48000 2", link.call_args.args[1])
            playback.link_player(link, conf, "viewer", side)
            self.assertEqual(link.call_args.args[0], 0)
            self.assertNotIn("sudo", link.call_args.args[1])
            self.assertIn("--player " + side, link.call_args.args[1])
        with self.assertRaises(ValueError):
            playback.link_player(link, conf, "left", "right")
        with self.assertRaises(ValueError):
            guest_audio.playback_command(Path("/bin"), "capture", 48000, 2)
        with self.assertRaises(ValueError):
            guest_audio.playback_command(Path("/bin"), "music", 500000, 3)
        args = guest_audio.playback_command(Path("/bin"), "music", 48000, 2)
        self.assertIn("--playback", args)
        self.assertIn("--device=stean", args)
        with (
            TemporaryDirectory() as tmp,
            patch.object(playback.threading, "Thread") as worker,
        ):
            master = playback.Stream("viewer", Path(tmp), 6144, Path(tmp))
            master.request(
                None, b'{"family":"game","name":"x","ticket":"test","groups":[]}'
            )
            worker.assert_not_called()
            self.assertEqual(master.destination()[0], "pw-play")

    def test_guest_output_is_private_and_has_no_input_source(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "usr/lib/pulse-17/modules").mkdir(parents=True)
            cmd, env = guest_audio.sink([root], root, root / "pcm")
            all_args = " ".join(map(str, cmd))
            self.assertIn("module-pipe-sink", all_args)
            self.assertIn("module-suspend-on-idle", all_args)
            self.assertIn("--daemonize=no", all_args)
            self.assertNotRegex(all_args, r"source|alsa|tcp|udev")
            self.assertIn("modules", env["LD_LIBRARY_PATH"])
            self.assertEqual(playback.player("left")[0], "pw-play")
