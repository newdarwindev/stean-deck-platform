"""Verify every slide destination, usable control, command and printed index."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/guide"))
from guide_catalog import button_map, map_data
from editions import EDITIONS


def entries(tree):
    for item in tree:
        if isinstance(item, list):
            yield from entries(item)
        else:
            yield item


def check(folder, target, slides_only=False):
    layout = EDITIONS[target]
    folder = folder / layout.folder
    data = json.loads((folder / "html/fixtures.json").read_bytes())
    book = folder / "pdf/stean-controller.pdf"
    assert data.pop("pdfSHA256") == hashlib.sha256(book.read_bytes()).hexdigest()
    assert data == button_map(map_data(target))
    commands = {cmd: seq for seq, cmd in data["bindings"].items()}
    photos = json.loads((ROOT / "modules/guide/gallery.json").read_bytes())["files"]
    pages = data["pages"]
    reader = PdfReader(book)
    assert len(pages) == len(reader.pages)
    assert [
        reader.get_destination_page_number(mark) + 1 for mark in entries(reader.outline)
    ] == list(range(1, len(pages) + 1))
    ids = {p.indirect_reference.idnum: index for index, p in enumerate(reader.pages, 1)}
    links = 0
    external = set()
    expected_urls = {data["url"] + name for name in data["paths"].values()}
    if not slides_only:
        handbook = PdfReader(folder / "pdf/stean-fixtures.pdf")
        book_urls = {
            item.get_object()["/A"]["/URI"]
            for p in handbook.pages
            for item in p.get("/Annots", [])
            if "/A" in item.get_object()
        }
        assert book_urls == expected_urls
    for seq, index in pages.items():
        page = reader.pages[index - 1]
        assert list(page.mediabox) == [0, 0, 1280, 720]
        visible = page.extract_text()
        assert layout.title.upper() in visible and target.upper() in visible
        assert layout.labels[seq[-1] if seq else "Start"] in visible
        assert (
            layout.left in visible
            and layout.right in visible
            and layout.reset in visible
        )
        assert "Last press" in visible and "BUTTONS IN ORDER" in visible
        assert f"{index:03}  /  {len(pages):03}" in visible, (index, visible[:180])
        if seq in data["bindings"]:
            assert data["bindings"][seq] in visible, (index, seq)
        dests = []
        for link in page.get("/Annots", []):
            obj = link.get_object()
            assert obj["/Subtype"] == "/Link"
            if "/A" in obj:
                assert obj["/A"]["/S"] == "/URI"
                url = obj["/A"]["/URI"]
                assert url == layout.url + data["paths"][seq] and url in visible
                assert url not in external
                external.add(url)
                continue
            dests.append(ids[obj["/Dest"][0].idnum])
        expected = [1, 1] + ([pages[seq[:-1]]] if seq else [])
        expected.extend(n for k, n in pages.items() if k and k[:-1] == seq)
        if seq in data["paths"]:
            path = data["paths"][seq]
            head = path.split("/")[0]
            if path in photos:
                images = [
                    ref.get_object()
                    for ref in page["/Resources"]["/XObject"].values()
                    if ref.get_object().get("/Subtype") == "/Image"
                ]
                assert len(images) == 1 and images[0]["/Width"] > 100, (
                    seq,
                    "missing reviewed image",
                )
            if head in {
                "img",
                "js",
                "ss",
                "elisp",
                "spindle",
                "mlabs",
                "game",
            } and path.split("/")[1] not in {"list", "focus", "exit"}:
                for action in ("focus", "exit"):
                    cmd = f".{head} {action}"
                    assert cmd in visible
                    expected.append(pages[commands[cmd]])
            elif path in {"guide/html", "guide/pdf"}:
                expected.append(pages[commands[data["bindings"][seq] + " exit"]])
        assert Counter(dests) == Counter(expected), (seq, dests, expected)
        links += len(dests)
    assert external == expected_urls
    print(
        f"{target} verified {len(external)} permanent links, {len(pages)} slides and bookmarks, {links} internal links, {len(data['bindings'])} exact prompts."
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slides-only", action="store_true")
    parser.add_argument("--folder", type=Path, default=ROOT / "output")
    parser.add_argument("--target", choices=(*EDITIONS, "both"), default="both")
    opts = parser.parse_args()
    for target in EDITIONS if opts.target == "both" else [opts.target]:
        check(opts.folder, target, opts.slides_only)
