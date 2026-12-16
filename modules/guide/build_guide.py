"""Build two standalone fixture guides from one validated directory."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from controller_art import COLORS, svg
from guide_catalog import BASE, button_map, commands, map_data

ROOT = BASE.parents[1]


def website(data):
    page = (BASE / "site.html").read_text(encoding="utf-8")
    selector = (
        (BASE / "selector.js")
        .read_text(encoding="utf-8")
        .replace("@COLORS@", json.dumps(COLORS))
    )
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    return (
        page.replace("@PAD@", svg())
        .replace("@SCRIPT@", selector)
        .replace("@DATA@", encoded)
    )


def check(book, web, data, count):
    from pypdf import PdfReader

    reader = PdfReader(book)
    if len(reader.pages) != count or not reader.outline:
        raise ValueError("Missing handbook page or navigation")
    text = "\n".join(page.extract_text() for page in reader.pages)
    for record in commands(data):
        if (
            record["cmd"] not in text
            or json.dumps(record["cmd"], ensure_ascii=False) not in web
        ):
            raise ValueError("Missing guide command " + record["cmd"])
    if any(marker in web for marker in ("@PAD@", "@DATA@", "@SCRIPT@", "@COLORS@")):
        raise ValueError("Unfilled website template")


def build(destination):
    from print_book import Book

    data = map_data()
    page = website(data)
    root = destination.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as folder:
        book = Path(folder) / "stean-fixtures.pdf"
        web = Path(folder) / "index.html"
        mapping = Path(folder) / "fixtures.json"
        mapping.write_text(
            json.dumps(button_map(data), ensure_ascii=False, separators=(",", ":"))
            + "\n",
            encoding="utf-8",
        )
        web.write_text(page, encoding="utf-8")
        count = Book(book, data).build()
        check(book, page, data, count)
        for name, file in (("html", web), ("pdf", book), ("html", mapping)):
            target = root / name / file.name
            target.parent.mkdir(parents=True, exist_ok=True)
            file.replace(target)
            print(f"{target.name}  sha256 {sha256(target.read_bytes()).hexdigest()}")
    print(
        f"{len(data['chapters'])} families · {data['count']} fixtures · {data['routes']} button sequences · {count} pages"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    build(parser.parse_args().output)
