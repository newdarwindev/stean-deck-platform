"""No network, local checkouts, or enrolled installations are needed for these tests."""

import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "platform"))
import ui_packages as ui
import ui_deps


class Packages(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.files = [("packaged/main/module.py", b"reviewed")]
        self.pins = {key: ui.digest(data) for key, data in self.files}

    def payload(self, entries):
        output = io.BytesIO()
        with tarfile.open(fileobj=output, mode="w:gz") as archive:
            for key, data in entries:
                info = tarfile.TarInfo(key)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        output.seek(0)
        return output

    def test_partitions_by_active_role(self):
        for role in ("left", "right", "viewer", "kiosk"):
            packages = {path.split("/")[1] for path in ui.files_for(role)}
            self.assertEqual("langfuse-monitor" in packages, role == "left")
            self.assertEqual("desktop-dashboard" in packages, role == "left")
            self.assertEqual(
                "homelike-kpi-conky" in packages, role in {"left", "right"}
            )
            self.assertEqual(
                "custom-estimated-thread-cost" in packages, role in {"left", "right"}
            )
            self.assertEqual("codex-fixture-pad" in packages, role in {"left", "right"})
            self.assertIn("lima-remote-desktop", packages)
            self.assertEqual("lima-remote-desktop-fonts" in packages, role == "viewer")
            self.assertEqual(
                len(ui.files_for(role, installed=True)),
                5 if role == "right" else 1 if role == "left" else 0,
            )

    def test_unreviewed_paths_commits_and_checkouts_are_refused(self):
        for invalid in (
            "",
            "/",
            "x/../../dir",
            "~/.config",
            "x//y",
            ".",
            "../foo",
            "A;echo",
        ):
            with self.assertRaises(ValueError):
                ui.relative(invalid)
        source = ui.manifest()
        manifest = self.root / "manifest.json"
        with patch.object(ui, "LOCK", manifest):
            for key, value in (
                ("repository", "unreviewed/user"),
                ("commit", "master"),
                ("root", "/config/"),
                ("roles", ["host"]),
                ("files", {"app.py": "ff"}),
            ):
                manifest.write_text(
                    json.dumps(
                        {"test": dict(source["langfuse-monitor"], **{key: value})}
                    )
                )
                with self.assertRaises(ValueError):
                    ui.manifest()
            local = source["strix-observe"]
            local["files"]["other"] = ui.digest(b"bad")
            manifest.write_text(json.dumps({"strix-observe": local}))
            with self.assertRaises(ValueError):
                ui.manifest()

    def test_receive_rejects_missing_modified_unexpected_or_duplicate(self):
        for rows in (
            [],
            [(self.files[0][0], b"drifted")],
            [("../outside", b"reviewed")],
            self.files * 2,
        ):
            with self.assertRaises(ValueError):
                ui.receive(self.payload(rows), self.root, self.pins)

    def test_release_archive_and_each_member_checked_before_staging(self):
        name = "custom-estimated-thread-cost"
        spec = ui.manifest()[name]
        self.assertEqual(spec["release"]["tag"], "v0.4.3")
        self.assertEqual(len(spec["files"]), 33)
        entries = [(name + "/run.py", b"demo")]
        spec["files"] = {"run.py": ui.digest(b"demo")}
        for files in [
            entries,
            entries * 2,
            [],
            [(name + "/run.py", b"modified")],
            [("../other", b"demo")],
        ]:
            raw = self.payload(files).read()
            spec["release"]["sha256"] = ui.digest(raw)
            target = self.root / (ui.digest(raw) + ".tar.gz")
            target.write_bytes(raw)
            if files == entries:
                self.assertEqual(
                    ui.released_files(spec, self.root), {"run.py": b"demo"}
                )
                target.write_bytes(b"partial")
            with self.assertRaises(ValueError):
                ui.released_files(spec, self.root)

    def test_cache_is_private_idempotent_and_verified_on_each_install(self):
        folder = ui.cache_root(self.root)
        ui.receive(self.payload(self.files), folder, self.pins)
        file = folder / self.files[0][0]
        self.assertEqual(file.stat().st_mode & 0o077, 0)
        before = file.stat().st_ino
        ui.receive(self.payload(self.files), folder, self.pins)
        self.assertEqual(file.stat().st_ino, before)
        with patch.object(ui, "files_for", return_value=self.pins):
            self.assertEqual(list(ui.for_guest(self.root, "left").values()), [file])
            file.write_text("changed")
            with self.assertRaises(ValueError):
                ui.for_guest(self.root, "left")
            file.unlink()
            file.symlink_to(self.root / "missing")
            with self.assertRaises(RuntimeError):
                ui.for_guest(self.root, "left")
            with self.assertRaises(ValueError):
                ui.store_file(file, b"content")

    def test_local_cache_accepts_only_exact_object(self):
        spec = ui.manifest()["langfuse-monitor"]
        repo = self.root / "langfuse-monitor"
        repo.mkdir()
        with (
            patch("ui_packages.subprocess.run") as run,
            patch.dict("os.environ", SDP_UI_CHECKOUTS=str(self.root)),
        ):
            run.return_value.returncode = 0
            self.assertEqual(ui.checkout(spec, self.root / "cache"), repo)
            run.assert_called_once()
            self.assertIn(spec["commit"] + "^{commit}", run.call_args.args[0])

    def test_rotation_probe_rejects_noop_or_unbounded_writer(self):
        with patch(
            "runpy.run_path",
            return_value={
                "write_log": lambda stream, path, size: path.write_bytes(stream.read())
            },
        ):
            with self.assertRaises(ValueError):
                ui.test_rotation(self.root)

    def test_cairo_never_replaces_pygobject(self):
        with (
            patch("ui_deps.cached") as cached,
            patch("ui_deps.write_payload") as payload,
        ):
            for info in ("kali-kali-rolling\namd64", "ubuntu-noble\namd64"):
                with self.assertRaises((RuntimeError, ValueError)):
                    ui_deps.install(
                        "left",
                        lambda *a, values=iter(["", info, "python3-gi 9.9"]): next(
                            values
                        ),
                        self.root,
                    )
            cached.assert_not_called()
            payload.assert_not_called()


if __name__ == "__main__":
    unittest.main()
