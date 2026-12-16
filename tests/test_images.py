"""App layers are derived from source and never copy running guest disks."""

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "platform"))
import fixture_guide
import image_gate
import image_guest as guest
import images
from payload import write_payload


class ImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.destination = self.root / "application"
        self.data = self.root / "module"
        self.data.write_text("unchanged")
        self.data.chmod(0o700)
        self.owner = os.getuid()

    def test_deterministic_with_changed_clock_umask_and_sort_order(self):
        other = self.root / "config"
        other.write_bytes(b"test")
        files = {"modules/script": self.data, "platform/config": other}
        first = images.layer(self.root, "left", files, True)
        os.utime(self.data, (10000, 10000))
        other.chmod(0o600)
        self.data.chmod(0o755)
        second = images.layer(
            self.root, "right", dict(reversed(list(files.items()))), True
        )
        self.assertEqual(first, second)
        self.assertEqual(second["files"]["platform/config"][1], 0o644)
        self.assertEqual(second["files"]["modules/script"][1], 0o755)
        self.assertEqual(images.layer(self.root, "left", files, False), first)

    def test_corrupt_transfer_changes_no_live_file(self):
        files = {"modules/script": self.data}
        with BytesIO() as stream:
            write_payload(stream, files)
            data = stream.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        self.assertEqual(
            guest.install(BytesIO(data), digest, self.destination, self.owner), 1
        )
        target = self.destination / "modules/script"
        meta = target.stat()
        self.assertEqual(
            guest.install(BytesIO(data), digest, self.destination, self.owner), 0
        )
        self.assertEqual(meta.st_ino, target.stat().st_ino)
        for damaged in (data[:-1], data + b"invalid"):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                guest.install(BytesIO(damaged), digest, self.destination, self.owner)
        self.assertEqual(target.read_bytes(), self.data.read_bytes())
        self.assertEqual(
            guest.compare(
                self.destination,
                images.inventory(files),
                set(guest.managed_files(self.destination)),
                owner=self.owner,
            ),
            0,
        )
        target.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "mode"):
            guest.compare(
                self.destination, images.inventory(files), set(files), owner=self.owner
            )

    def test_unknown_revisions_and_archives_are_preserved(self):
        source = self.root / "old"
        source.write_bytes(b"old module")
        source.chmod(0o644)
        backup = self.root / "rollback"
        with patch.dict(guest.RETIRED, {"old": guest.stamp(source)[0]}):
            with self.assertRaisesRegex(ValueError, "Unexpected file"):
                guest.compare(self.root, {}, {"old", "module"}, backup, self.owner)
            self.assertTrue(source.is_file())
            with self.assertRaisesRegex(ValueError, "Unexpected file"):
                guest.compare(self.root, {}, {"old"}, owner=self.owner)
            self.assertEqual(
                guest.compare(self.root, {}, {"old"}, backup, self.owner), 1
            )
            (copy,) = backup.iterdir()
            self.assertEqual(copy.read_bytes(), b"old module")
            source.write_bytes(b"modified")
            source.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "Unexpected file"):
                guest.compare(self.root, {}, {"old"}, backup, self.owner)
            self.assertEqual(source.read_bytes(), b"modified")
            source.write_bytes(copy.read_bytes())
            with self.assertRaisesRegex(ValueError, "Existing rollback"):
                guest.compare(self.root, {}, {"old"}, backup, self.owner)
            self.assertTrue(source.exists())

    def test_no_links_or_escape_from_app_root(self):
        self.destination.mkdir()
        (self.destination / "modules").symlink_to(self.root)
        for name in ("./x", "a/./b", "a//b", "a\nb", "a/", "../x"):
            with self.assertRaises(ValueError):
                write_payload(BytesIO(), {name: self.data})
        with self.assertRaises(ValueError):
            write_payload(BytesIO(), {"x": self.destination / "modules"})
        with BytesIO() as stream:
            write_payload(stream, {"modules/file": self.data})
            data = stream.getvalue()
            with self.assertRaises(ValueError):
                guest.install(
                    BytesIO(data),
                    hashlib.sha256(data).hexdigest(),
                    self.destination,
                    self.owner,
                )
            self.assertFalse((self.root / "file").exists())
        with BytesIO() as forged:
            with tarfile.open(fileobj=forged, mode="w:gz") as archive:
                archive.addfile(tarfile.TarInfo("../unsafe"))
            digest = hashlib.sha256(forged.getvalue()).hexdigest()
            forged.seek(0)
            with self.assertRaises(ValueError):
                guest.install(forged, digest, self.destination, self.owner)

    def test_only_managed_roles_receive_their_edition(self):
        docs = {"guide/" + name: None for name in fixture_guide.FILES}
        for edition in ("strix", "bazzite"):
            profile = json.loads((ROOT / f"profiles/{edition}.json").read_text())
            self.assertEqual(images.edition_for(profile), edition)
            for role in profile["roles"]:
                selection = images.layer_files({}, docs, {}, role)
                self.assertEqual(
                    set(selection),
                    set(docs)
                    if role in ("left", "right")
                    else fixture_guide.VIEWER
                    if role == "viewer"
                    else set(),
                )
        with self.assertRaises(ValueError):
            images.layer_files({}, docs, {}, "unregistered")

    def test_image_rejects_the_other_controller_edition(self):
        (self.root / "cache").mkdir()
        mapping = {"controller": {"target": "strix", "id": "gamecube"}}
        self.data.write_text(json.dumps(mapping))
        profile = json.loads((ROOT / "profiles/bazzite.json").read_text())
        with patch(
            "images.fixture_guide.verified",
            return_value={"guide/fixtures.json": self.data},
        ):
            with self.assertRaisesRegex(ValueError, "edition"):
                images.Images(self.root, profile, build=True)

    def test_only_known_enrolled_factory_source_directories_can_migrate(self):
        from types import SimpleNamespace
        import stat

        meta = SimpleNamespace(st_uid=1000, st_gid=1000, st_mode=stat.S_IFDIR | 0o775)
        path = self.root / "modules/desktop"
        with (
            patch.object(guest, "APP", self.root),
            patch.object(guest, "BACKUP", self.root / "backup"),
        ):
            self.assertFalse(guest.legacy_directory(path, self.root, meta))
            (self.root / ".persistent-workstation").touch()
            self.assertTrue(guest.legacy_directory(path, self.root, meta))
            meta.st_mode = stat.S_IFDIR | 0o755
            self.assertTrue(guest.legacy_directory(path, self.root, meta))
            (self.root / ".persistent-workstation").unlink()
            (self.root / "stean-original.tgz").write_bytes(b"retained rollback")
            self.assertTrue(guest.legacy_directory(path, self.root, meta))
            file_meta = SimpleNamespace(
                st_uid=1000,
                st_gid=1000,
                st_mode=stat.S_IFREG | 0o644,
                st_nlink=1,
            )
            self.assertTrue(
                guest.legacy_file(
                    self.root / "modules/desktop/console.py", self.root, file_meta
                )
            )
            file_meta.st_mode = stat.S_IFREG | 0o600
            self.assertFalse(
                guest.legacy_file(self.root / "modules/desktop/console.py", self.root, file_meta)
            )
            for name in ("guide", "modules-other", "packaged", "state"):
                self.assertFalse(
                    guest.legacy_directory(self.root / name, self.root, meta)
                )
            meta.st_uid = 1001
            self.assertFalse(guest.legacy_directory(path, self.root, meta))
            meta.st_uid = 1000
            meta.st_mode = stat.S_IFDIR | 0o700
            self.assertFalse(guest.legacy_directory(path, self.root, meta))
            meta.st_mode = stat.S_IFLNK | 0o775
            self.assertFalse(guest.legacy_directory(path, self.root, meta))
        self.destination.mkdir()
        self.destination.chmod(0o775)
        with self.assertRaises(ValueError):
            guest.check_parent(self.destination, self.root, self.owner, migrate=True)
        self.assertEqual(self.destination.stat().st_mode & 0o777, 0o775)

    def test_profile_chain_and_actual_qemu_arguments_must_match(self):
        state = self.root
        profile = json.loads((ROOT / "profiles/strix.json").read_text())
        spec = profile["roles"]["right"]
        chain = []
        for path, size in (
            ("right/root.qcow2", 96),
            ("factory-kali/base.qcow2", 32),
            ("cache/kali-cloud.qcow2", 25),
        ):
            f = state / path
            f.parent.mkdir()
            f.touch()
            chain.append(
                {"format": "qcow2", "virtual-size": size * 1024**3, "filename": str(f)}
            )
        args = [
            "-enable-kvm",
            "-smp",
            "2",
            "-m",
            "2304",
            "-name",
            "sdp-right",
            "-drive",
            f"file={state}/right/root.qcow2,if=virtio,format=qcow2,discard=unmap",
            "-drive",
            f"file={state}/right/seed.iso,media=cdrom,readonly=on",
            "-netdev",
            "user,id=ctl,restrict=on,hostfwd=tcp:127.0.0.1:32212-:22",
            "-netdev",
            f"stream,id=private,server=off,addr.type=unix,addr.path={state}/l2.sock,reconnect-ms=1000",
        ]

        def validate():
            image_gate.validate_chain(
                state, "right", spec, "kali-cloud.qcow2", chain, args
            )

        validate()
        for i in (2, 4, 7, 9, 11, 13):
            with self.subTest(i=i), self.assertRaises(ValueError):
                args[i] += "x"
                validate()
            args[i] = args[i][:-1]
        chain[2]["filename"] = str(self.data)
        with self.assertRaisesRegex(ValueError, "backing"):
            validate()
