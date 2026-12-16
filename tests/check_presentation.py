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


def entries(tree):
    for item in tree:
        if isinstance(item, list):
            yield from entries(item)
        else:
            yield item


def check(folder):
    data = json.loads((folder / "html/fixtures.json").read_bytes())
    book = folder / "pdf/stean-controller.pdf"
    assert data.pop("pdfSHA256") == hashlib.sha256(book.read_bytes()).hexdigest()
    assert data == button_map(map_data())
    pages = data["pages"]
    reader = PdfReader(book)
    assert len(pages) == len(reader.pages)
    assert [
        reader.get_destination_page_number(mark) + 1 for mark in entries(reader.outline)
    ] == list(range(1, len(pages) + 1))
    ids = {p.indirect_reference.idnum: index for index, p in enumerate(reader.pages, 1)}
    links = 0
    for seq, index in pages.items():
        page = reader.pages[index - 1]
        assert list(page.mediabox) == [0, 0, 1280, 720]
        visible = page.extract_text()
        assert "Last press" in visible and "BUTTONS IN ORDER" in visible
        assert f"{index:03}  /  {len(pages):03}" in visible, (index, visible[:180])
        if seq in data["bindings"]:
            assert data["bindings"][seq] in visible, (index, seq)
        dests = []
        for link in page.get("/Annots", []):
            obj = link.get_object()
            assert obj["/Subtype"] == "/Link" and "/A" not in obj
            dests.append(ids[obj["/Dest"][0].idnum])
        expected = [1, 1] + ([pages[seq[:-1]]] if seq else [])
        expected.extend(n for k, n in pages.items() if k and k[:-1] == seq)
        assert Counter(dests) == Counter(expected), (seq, dests, expected)
        links += len(dests)
    print(
        f"Verified {len(pages)} slides and bookmarks, {links} internal links, {len(data['bindings'])} exact prompts."
    )


if __name__ == "__main__":
    check(ROOT / "output")
