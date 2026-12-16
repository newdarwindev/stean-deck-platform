"""Known fixture names, guest transfer boundary and expendable Viewer index."""

import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile

GUIDE = Path("/opt/stean/guide/fixtures.json")
CACHE = Path.home() / ".cache/stean/fixture-previews"
SPOOL = Path(f"/run/user/{os.getuid()}/stean-previews")
MAX_SIZE = 384 * 1024
MAX_PENDING = 12
VISUAL = {"js", "game", "ss", "img", "elisp", "spindle", "mlabs"}
READERS = {"guide/html", "guide/pdf"}
PANELS = {"dash/kiosk", "dash/resources", "dash/kpi", "dash/repos", "dash/controls"}


def supported(path):
    if not isinstance(path, str) or len(path) > 96:
        return False
    if path in READERS or path in PANELS:
        return True
    fields = path.split("/")
    return (
        fields[0] in VISUAL
        and len(fields) == (3 if fields[0] == "ss" else 2)
        and fields[1] not in ("exit", "list", "focus")
        and bool(re.fullmatch("[a-z0-9][a-z0-9-]*", fields[1]))
        and (len(fields) == 2 or fields[-1] in ("1", "2", "3"))
    )


def catalog(data):
    paths = data.get("paths") if isinstance(data, dict) else None
    if not isinstance(paths, dict):
        raise ValueError("Missing fixture paths")
    return {
        route: path
        for route, path in paths.items()
        if isinstance(route, str)
        and re.fullmatch("[ABXYZ↑←↓→]{1,12}", route)
        and supported(path)
    }


def lookup(data):
    return {path.replace("/", "-"): path for path in catalog(data).values()}


def resolve(keys, tag, title):
    if tag == "img":
        if not title.startswith("Stean Studio · "):
            return
        tag = "img-" + title.removeprefix("Stean Studio · ")
    return keys.get(tag) or (keys.get(tag + "-1") if tag.startswith("ss-") else None)


def latest(paths, stamps):
    """One newest representative per incomplete button group, as well as each leaf."""
    result = {}
    for seq, path in paths.items():
        if path not in stamps:
            continue
        for i in range(1, len(seq) + 1):
            group = seq[:i]
            if group not in result or stamps[path] > stamps[result[group]]:
                result[group] = path
    return result


LEAF = (52, 162, 818, 279)
WINDOW = (52, 162, 536, 466)


def panel(path):
    return WINDOW if supported(path) else LEAF


def cards(choices):
    """Single page coordinate system shared by ReportLab and the live Viewer."""
    if not choices:
        return
    cols = 3 if len(choices) > 4 or len(choices) == 3 else 2
    rows = (len(choices) + cols - 1) // cols
    gap = 14
    w = (850 - (cols - 1) * gap) / cols
    h = (498 - (rows - 1) * gap) / rows
    for i, child in enumerate(choices):
        x = 36 + (i % cols) * (w + gap)
        y = 146 + (i // cols) * (h + gap)
        preview = (x + 10, y + 10, w - 20, h - 73 if rows == 3 else min(h - 94, 220))
        yield child, rows, (x, y, w, h), preview


def slide_boxes(data):
    tree = {seq: [] for seq in data["pages"]}
    for seq in tree:
        if seq:
            tree[seq[:-1]].append(seq)
    return {
        data["pages"][seq]: [(seq, panel(data["paths"][seq]))]
        if seq in data["bindings"]
        else [(child, box) for child, _, _, box in cards(children)]
        for seq, children in tree.items()
    }


def visible(paths, boxes, folder=CACHE):
    """A replaced file invalidates the next display, without a new PDF or timer."""
    sources = {p.replace("/", "_") + ".jpg": p for p in paths.values()}
    stamps = {}
    for item in folder.glob("*.jpg"):
        if item.name not in sources or item.is_symlink():
            continue
        try:
            meta = item.stat()
        except OSError:
            continue
        if 100 < meta.st_size <= MAX_SIZE:
            stamps[sources[item.name]] = meta.st_mtime_ns
    best = latest(paths, stamps)
    for seq, box in boxes:
        if seq in best:
            yield filename(folder, best[seq]), box


def atomic(folder, name, content):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        try:
            f.write(content)
            f.flush()
            os.replace(f.name, folder / name)
        finally:
            Path(f.name).unlink(missing_ok=True)


def filename(folder, path):
    if not supported(path):
        raise ValueError("Unknown preview")
    return folder / (path.replace("/", "_") + ".jpg")


def ticket(tag):
    return isinstance(tag, str) and bool(re.fullmatch("[0-9a-f]{32}", tag))


def image_bytes(data):
    if (
        not 100 < len(data) <= MAX_SIZE
        or not data.startswith(b"\xff\xd8\xff")
        or not data.endswith(b"\xff\xd9")
    ):
        raise ValueError("Expected a bounded JPEG")
    return data


def queued(folder, tag):
    if not ticket(tag):
        raise ValueError("Unknown preview ticket")
    path = folder / (tag + ".jpg")
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > MAX_SIZE
        or path.stat().st_uid != os.getuid()
    ):
        raise ValueError("Invalid preview")
    return image_bytes(path.read_bytes())


def enqueue(folder, data):
    import uuid

    tag = uuid.uuid4().hex
    atomic(folder, tag + ".jpg", image_bytes(data))
    items = sorted(
        (p for p in folder.glob("*.jpg") if ticket(p.stem)),
        key=lambda f: f.stat().st_mtime_ns,
        reverse=True,
    )
    for p in items[MAX_PENDING:]:
        p.unlink(missing_ok=True)
    return tag


def receive(folder, path, content, names, stamp=None):
    if path not in names:
        raise ValueError("Fixture is not in the installed guide")
    dest = filename(folder, path)
    if stamp is not None and (
        not isinstance(stamp, str)
        or not re.fullmatch("[0-9]{16,19}", stamp)
        or int(stamp) > 2**63 - 1
    ):
        raise ValueError("Invalid capture time")
    atomic(folder, dest.name, image_bytes(content))
    if stamp is not None:
        os.utime(dest, ns=(int(stamp), int(stamp)))


def inventory(folder, names):
    result = {}
    for path in names:
        file = filename(folder, path)
        try:
            if file.is_symlink() or not file.is_file():
                continue
            meta = file.stat()
            if 100 < meta.st_size <= MAX_SIZE:
                result[path] = [
                    hashlib.sha256(file.read_bytes()).hexdigest(),
                    meta.st_mtime_ns,
                ]
        except OSError:
            continue  # A replaced or deleted file can be restored on the next pass.
    return result


def main(args):
    role = socket.gethostname().split(".")[0]
    if role in ("left", "right") and len(args) == 2 and args[0] == "pull":
        sys.stdout.buffer.write(queued(SPOOL, args[1]))
        return
    if role == "viewer":
        names = catalog(json.loads(GUIDE.read_bytes())).values()
        if args == ["list"]:
            print(json.dumps(inventory(CACHE, names)))
            return
        if len(args) == 3 and args[0] == "push":
            receive(CACHE, args[1], sys.stdin.buffer.read(MAX_SIZE + 1), names, args[2])
            return
    raise SystemExit("Unsupported preview request")


if __name__ == "__main__":
    os.umask(0o077)
    main(sys.argv[1:])
