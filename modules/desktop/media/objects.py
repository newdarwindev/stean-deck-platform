"""Keyless, workstation-local S3 for the most recent rendered fixture windows."""

import hashlib
from http.client import HTTPConnection, HTTPException
from io import BytesIO
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "viewer"))
import previews

RELEASE = "rclone-v1.76.1-linux-amd64"
URL = "https://downloads.rclone.org/v1.76.1/" + RELEASE + ".zip"
ARCHIVE = "76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31"
BINARY = "61cf690cecc327eb3d9cfa0fcb2555f1a068c580ab59ae2bbd87f15ddd9c2192"
TOOL = "/opt/stean/modules/desktop/viewer/previews.py"
BUCKET = "stean-previews"
ENDPOINT = "stean-previews.sock"
ERRORS = (ValueError, OSError, HTTPException, subprocess.SubprocessError)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def executable(cache):
    path = cache / RELEASE
    if path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != BINARY:
        raise ValueError("S3 executable is absent or changed")
    return path


def stage(cache):
    target = cache / RELEASE
    if not target.exists() and not target.is_symlink():
        with tempfile.TemporaryDirectory(dir=cache) as folder:
            zipped = Path(folder) / "rclone.zip"
            subprocess.run(
                [
                    "curl",
                    "--proto",
                    "=https",
                    "--retry",
                    "3",
                    "--max-time",
                    "120",
                    "-fsSL",
                    URL,
                    "-o",
                    zipped,
                ],
                check=True,
            )
            if sha(zipped.read_bytes()) != ARCHIVE:
                raise ValueError("Unverified S3 archive")
            with ZipFile(zipped) as bundle:
                data = bundle.read(RELEASE + "/rclone")
            if sha(data) != BINARY:
                raise ValueError("Unverified S3 binary")
            file = Path(folder) / "rclone"
            file.write_bytes(data)
            file.chmod(0o700)
            file.replace(target)
    executable(cache)


class Transport(HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=5)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(str(self.path))


def request(endpoint, method, key="", content=None):
    if method not in {"GET", "PUT"} or (method == "PUT" and not key):
        raise ValueError("Invalid preview request")
    if key and not previews.supported(key):
        raise ValueError("Unregistered fixture path")
    object_path = f"/{BUCKET}/" + (key + ".jpg" if key else "")
    channel = Transport(endpoint)
    try:
        channel.request(
            method,
            object_path,
            body=content,
            headers={"Content-Type": "image/jpeg"} if content else {},
        )
        result = channel.getresponse()
        body = result.read(previews.MAX_SIZE + 1)
        if result.status != 200 or len(body) > previews.MAX_SIZE:
            raise OSError("Stean S3 request failed")
        return body
    finally:
        channel.close()


def put(endpoint, path, data):
    request(endpoint, "PUT", path, previews.image_bytes(data))
    stored = request(endpoint, "GET", path)
    if stored != data:
        raise OSError("S3 readback differed")
    return stored


def normalize(data):
    # No guest filenames, metadata, EXIF, or attachments enter the object store.
    from PIL import Image

    try:
        jpeg = Image.open(BytesIO(previews.image_bytes(data)), formats=["JPEG"])
    except Image.DecompressionBombError as exc:
        raise ValueError("Excessive fixture dimensions") from exc
    with jpeg as image:
        if min(image.size) < 64 or image.width > 1024 or image.height > 800:
            raise ValueError("Invalid fixture dimensions")
        rgb = image.convert("RGB")
        rgb.info.clear()
        for q in (89, 78, 62):
            out = BytesIO()
            rgb.save(out, format="JPEG", quality=q, optimize=True)
            if len(out.getvalue()) <= previews.MAX_SIZE:
                return previews.image_bytes(out.getvalue())
    raise ValueError("Preview size exceeded")


def serve(binary, root, endpoint):
    bucket = root / BUCKET
    for path in (root, bucket):
        if path.is_symlink():
            raise ValueError("Unexpected object store")
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.stat().st_uid != os.getuid():
            raise ValueError("Unexpected object owner")
    if (
        not endpoint.is_symlink()
        and endpoint.is_socket()
        and endpoint.stat().st_uid == os.getuid()
    ):
        endpoint.unlink()
    if endpoint.exists() or endpoint.is_symlink():
        raise ValueError("A different file owns the preview socket")
    # No inherited remote configuration. The socket is local, with no TCP
    # listener, cloud credentials, or access to Langfuse's storage.
    return subprocess.Popen(
        [
            binary,
            "serve",
            "s3",
            "--config",
            "/dev/null",
            "--addr",
            endpoint,
            "--log-level",
            "ERROR",
            "--checkers",
            "2",
            "--transfers",
            "1",
            root,
        ],
        env={"GOMAXPROCS": "1", "HOME": str(root.parent), "PATH": "/usr/bin:/bin"},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        umask=0o077,
    )


class Store:
    def __init__(self, runtime, state, profile):
        self.runtime = runtime
        self.state = state
        self.profile = profile
        self.endpoint = runtime / ENDPOINT
        self.root = state.parent / "assets" / "fixtures-s3"
        self.pending = queue.Queue(2 * previews.MAX_PENDING)
        self.names = set(
            previews.catalog(
                json.loads((state / "cache/fixture-guide/fixtures.json").read_bytes())
            ).values()
        )
        self.counter = 0

    def submit(self, role, name, tag):
        if (
            role not in ("left", "right")
            or not previews.ticket(tag)
            or not isinstance(name, str)
            or name not in self.names
        ):
            return False
        try:
            self.pending.put_nowait((role, name, tag))
        except queue.Full:
            return False
        return True

    def guest(self, role, verb, argument="", data=None):
        from guest import ssh
        import shlex

        args = ["exec"]
        if role != "viewer":
            args += ["sudo", "-nHu", "operator"]
        args += ["python3", "-B", TOOL, verb]
        if argument:
            args.append(argument)
        if role == "viewer" and verb == "push":
            if argument not in self.names:
                raise ValueError("Missing preview")
            path = self.root / BUCKET / (argument + ".jpg")
            args.append(str(path.stat().st_mtime_ns))
        return ssh(
            self.profile["roles"][role]["ssh"],
            shlex.join(args),
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=9,
        ).stdout

    def upload(self, role, name, tag):
        if shutil.disk_usage(self.root).free < 2 * 1024**3:
            raise OSError("Preview storage reserve reached")
        data = normalize(self.guest(role, "pull", tag))
        result = put(self.endpoint, name, data)
        self.counter += 1
        self.guest("viewer", "push", name, result)

    def restore(self):
        # The Viewer can be replaced. Rebuild its small disposable cache from
        # retained objects, in chronological order, without changing the PDF.
        seen = json.loads(self.guest("viewer", "list"))
        if not isinstance(seen, dict):
            raise ValueError("Invalid Viewer inventory")
        bucket = self.root / BUCKET
        items = []
        for path in self.names:
            obj = bucket / (path + ".jpg")
            if (
                obj.is_file()
                and not obj.is_symlink()
                and obj.stat().st_size <= previews.MAX_SIZE
                and seen.get(path) != [sha(obj.read_bytes()), obj.stat().st_mtime_ns]
            ):
                items.append((obj.stat().st_mtime_ns, path))
        for _, path in sorted(items):
            if self.pending.qsize() > 0:
                return False
            self.guest(
                "viewer",
                "push",
                path,
                previews.image_bytes(request(self.endpoint, "GET", path)),
            )
        return True

    def status(self, state):
        try:
            previews.atomic(
                self.runtime,
                "stean-previews.json",
                json.dumps(
                    {"state": state, "writes": self.counter, "at": int(time.time())}
                ).encode(),
            )
        except OSError:
            pass

    @staticmethod
    def stop(proc):
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)

    def run(self):
        proc = None
        due = 0
        retry = 0
        task = None
        while True:
            try:
                if (
                    proc is None
                    or proc.poll() is not None
                    or not self.endpoint.is_socket()
                ):
                    self.stop(proc)
                    proc = serve(
                        executable(self.state / "cache"), self.root, self.endpoint
                    )
                    for _ in range(60):
                        if proc.poll() is not None or self.endpoint.is_socket():
                            break
                        time.sleep(0.08)
                    due = 0
                    self.status("starting")
                if time.monotonic() > due and not task and self.pending.empty():
                    try:
                        request(self.endpoint, "GET")
                    except ERRORS:
                        self.stop(proc)
                        raise
                    restored = self.restore()
                    self.status("ready")
                    retry = 0
                    due = time.monotonic() + (240 if restored else 10)
                if not task:
                    try:
                        task = self.pending.get(timeout=2)
                    except queue.Empty:
                        continue
                self.upload(*task)
                self.status("ready")
                task = None
                retry = 0
            except ERRORS:
                self.status("retrying")
                due = 0
                retry += 1
                if retry >= 3:
                    task = None
                    retry = 0
                time.sleep(2)


def start(runtime, state, profile):
    try:
        store = Store(runtime, state, profile)
    except (OSError, ValueError, KeyError, TypeError):
        # If a deployment is interrupted the workstation must remain reachable.
        print(
            "Preview catalogue unavailable. Restore the verified guide.",
            file=sys.stderr,
        )
        return None
    threading.Thread(target=store.run, daemon=True, name="fixture-previews").start()
    return store
