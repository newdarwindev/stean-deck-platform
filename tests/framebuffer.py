"""Check actual QEMU pixels in both RDP frames and the terminal below them."""

import hashlib
import json
from pathlib import Path
import socket
import tempfile


def inspect(state, frames):
    with (
        tempfile.TemporaryDirectory(dir=state) as tmp,
        socket.socket(socket.AF_UNIX) as sock,
    ):
        tmp = Path(tmp) / "viewer.ppm"
        sock.settimeout(12)
        sock.connect(str(state / "viewer/qmp.sock"))
        with sock.makefile("rwb", buffering=0) as stream:
            assert "QMP" in json.loads(stream.readline())
            for cmd in (
                {"execute": "qmp_capabilities"},
                {"execute": "screendump", "arguments": {"filename": str(tmp)}},
            ):
                stream.write(json.dumps(cmd).encode() + b"\n")
                while True:
                    response = json.loads(stream.readline())
                    if "error" in response:
                        raise ValueError(response["error"])
                    if "return" in response:
                        break
        with tmp.open("rb") as f:
            assert f.readline().strip() == b"P6"
            w, h = map(int, f.readline().split())
            assert f.readline().strip() == b"255"
            pixels = f.read()
    stride, extra = divmod(len(pixels), h)
    assert not extra and stride in (w * 3, (w * 3 + 3) // 4 * 4)
    counts = {}
    for title in ("Left RDP", "Right RDP", "SSH Workbench"):
        _, x, y, width, height = frames[title]
        assert 0 <= x < x + width <= w and 0 <= y < y + height <= h
        colors = {
            pixels[row * stride + col * 3 : row * stride + col * 3 + 3]
            for row in range(y + 8, y + height - 5, 7)
            for col in range(x + 6, x + width - 5, 7)
        }
        assert len(colors) >= 12, (title, len(colors))
        counts[title] = len(colors)
    digest = hashlib.sha256()
    for y in range(h):
        digest.update(pixels[y * stride : y * stride + w * 3])
    return dict(width=w, height=h, colorsByFrame=counts, sha256=digest.hexdigest())
