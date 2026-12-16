"""Build the handbook, indexed slides, website and gamepad map from one validated directory."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from controller_art import COLORS, svg, silhouettes
from guide_catalog import BASE, button_map, commands, map_data

ROOT = BASE.parents[1]


def website(data):
    page = (BASE / "site.html").read_text(encoding="utf-8")
    selector = (
        (BASE / "selector.js")
        .read_text(encoding="utf-8")
        .replace("@COLORS@", json.dumps(COLORS))
        .replace("@SHAPES@", json.dumps(silhouettes()))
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
    if any(
        marker in web
        for marker in ("@PAD@", "@DATA@", "@SCRIPT@", "@COLORS@", "@SHAPES@")
    ):
        raise ValueError("Unfilled website template")


def build(destination, mode="all"):
    from print_book import Book
    from presentation import Slides
    from pypdf import PdfReader

    data = map_data()
    root = destination.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as folder:
        folder = Path(folder)
        files = []
        if mode != "presentation":
            page = website(data)
            book = folder / "stean-fixtures.pdf"
            web = folder / "index.html"
            web.write_text(page, encoding="utf-8")
            count = Book(book, data).build()
            check(book, page, data, count)
            files.extend([("html", web), ("pdf", book)])
            print(f"Handbook · {count} pages")
        if mode != "handbook":
            slides = folder / "stean-controller.pdf"
            mapping = folder / "fixtures.json"
            info = button_map(data)
            total = Slides(slides, data).build()
            reader = PdfReader(slides)
            if len(reader.pages) != total or len(info["pages"]) != total:
                raise ValueError("Incomplete controller projection")
            if len(reader.outline) != 2:
                raise ValueError("Incomplete controller bookmarks")
            info["pdfSHA256"] = sha256(slides.read_bytes()).hexdigest()
            mapping.write_text(
                json.dumps(info, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
            if json.loads(mapping.read_bytes()) != info:
                raise ValueError("Unusable button index")
            files.extend([("pdf", slides), ("html", mapping)])
            print(f"Presentation · {total} pages")
        for name, file in files:
            target = root / name / file.name
            target.parent.mkdir(parents=True, exist_ok=True)
            file.replace(target)
            print(f"{target.name}  sha256 {sha256(target.read_bytes()).hexdigest()}")
    print(
        f"{len(data['chapters'])} families · {data['count']} fixtures · {data['routes']} button sequences"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    parser.add_argument(
        "--mode", choices=("all", "handbook", "presentation"), default="all"
    )
    opts = parser.parse_args()
    build(opts.output, opts.mode)
