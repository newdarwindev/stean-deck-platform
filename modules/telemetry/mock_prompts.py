"""Offline fixture directory. Only exact, single-line dot commands are special."""

import re
from functools import lru_cache
from pathlib import Path

import mock_fleet
import mock_speech
from mock_dash import ACTIONS
from mock_display import CONTROLLED, CONTROLS
from mock_langfuse import REPORTS
from mock_sources import entries, render

ROOT = Path(__file__).with_name("fixtures")
GREETINGS = (ROOT / "hi.txt").read_text(encoding="utf-8").splitlines()
HI = re.compile(r"(?:\.?hi[!.?]*|\[stean:hi\])", re.IGNORECASE | re.ASCII)

SYNOPSIS = {
    "hi": "Rotate through short greetings, or pick a number.",
    "js": "Play an original offline game in one HTML file.",
    "elisp": "Load an interactive game in its own Emacs buffer.",
    "sh": "Read-only diagnostics for local networking and containers.",
    "gh": "GitHub CLI recipes for a repository you choose.",
    "gha": "Manual GitHub Actions workflows to review and adapt.",
    "dash": "Live view controls for this guest. LEFT and RIGHT mark specific desktops.",
    "viewer": "Copy a layout command into a local Viewer terminal.",
    "langfuse": "Live aggregate reports from the guest’s Langfuse project.",
    "game": "Open-source Linux games and emulators paired with homebrew ROMs.",
    "ss": "Windowed screensaver collections. No idle or lock settings change.",
    "img": "Browse original artwork, prompts, diagrams and interface studies.",
    "tts": "Play speech or 12 seconds of music on Strix. Try .tts music Warm jazz.",
    "spindle": "Runspindle sites, fullscreen in this guest. Type .spindle for home.",
    "mlabs": "Meeting Lab sites, fullscreen in this guest. .mlab also works.",
    "card": "Exhibit cards with a verified read-only Codex tool call.",
}


@lru_cache(maxsize=1)
def catalog():
    books = {
        "hi": {f"{i:02}": text for i, text in enumerate(GREETINGS, 1)},
        "dash": ACTIONS,
        "langfuse": REPORTS,
    }
    for path in sorted(ROOT.glob("*/index.json")):
        records = entries(path.parent.name)
        books[path.parent.name] = {key: item["title"] for key, item in records.items()}
    return books


def contents(cards):
    result = dict(catalog())
    result["card"] = {name: name.replace("-", " ").title() for name in cards}
    return {key: result[key] for key in SYNOPSIS if key in result}


def table(labels, rows):
    header = [labels, ["---"] * len(labels)]
    return "\n".join("| " + " | ".join(row) + " |" for row in [*header, *rows])


GROUPS = (
    ("Work", ("dash", "viewer", "sh", "langfuse")),
    ("Sites", ("spindle", "mlabs", "gh", "gha")),
    ("Play", ("game", "ss", "js", "elisp")),
    ("Create", ("img", "tts", "hi", "card")),
)


def family_map(books):
    """Keep the selected families visible at the bottom of a short Codex pane."""
    lines = []
    for label, keys in GROUPS:
        commands = " ".join("." + key for key in keys if key in books)
        if commands:
            lines.append(f"**{label}** `{commands}`")
    return "  \n".join(
        "    ·    ".join(lines[i : i + 2]) for i in range(0, len(lines), 2)
    )


def directory(books, full=False):
    count = sum(len(book) for book in books.values())
    parts = [
        f"**Stean Deck · {count} fixtures**",
        mock_fleet.HINT,
        "Enter `.family list` for descriptions or `.family name` to select one. Try `.dash status`. Open `..pdf`, `..html` or `...` for both. Append ` exit` to close a guide or modal family.",
        table(
            ["Family", "Count", "Synopsis"],
            [
                [f"`.{key}`", str(len(book)), SYNOPSIS[key]]
                for key, book in books.items()
            ],
        ),
    ]
    if not full:
        return "\n\n".join(
            [
                *parts,
                "Use `.family list` for choices or `.. all` for every table.",
                family_map(books),
            ]
        )
    for family, book in books.items():
        names = list(book)
        n = 3
        groups = [names[i : i + n] for i in range(0, len(names), n)]
        groups[-1] += [""] * (n - len(groups[-1]))
        parts += [f"**.{family} list**", table(["Name", "Name", "Name"], groups)]
    return "\n\n".join([*parts, family_map(books)])


def listing(family, book):
    first = f".{family} {next(iter(book))}" + (" Hello" if family == "tts" else "")
    controls = (
        " Describe a track with `.tts music Warm jazz`, `.tts music-flex Synthwave` or `.tts music-sft Acoustic folk`."
        if family == "tts"
        else f" Use `.{family} focus` to return or `.{family} exit` to close."
        if family in CONTROLLED
        else " Use `.dash exit` to restore the normal tiles."
        if family == "dash"
        else " Use `.viewer exit` for the Viewer reset command."
        if family == "viewer"
        else ""
    )
    return "\n\n".join(
        (
            f"**.{family} · {len(book)} fixtures**  {SYNOPSIS[family]}",
            f"Enter `{first}` to try the first one.{controls} Use `..` for all families.",
            table(
                ["Command", "Description"],
                [
                    [f"`.{family} {name}`", title.replace("|", "/")]
                    for name, title in book.items()
                ],
            ),
        )
    )


def direct_reply(prompts, cards):
    """Count earlier user prompts so retries need no mutable session state."""
    if not prompts:
        return None
    prompt = prompts[-1].strip()
    if request := mock_fleet.parse(prompt):
        return request
    if HI.fullmatch(prompt):
        cursor = sum(bool(HI.fullmatch(p.strip())) for p in prompts[:-1])
        i = cursor % len(GREETINGS)
        return {"id": f"hi-{i + 1}", "reply": GREETINGS[i]}
    if prompt.lower().startswith(".tts") and (request := mock_speech.parse(prompt)):
        return request
    close = re.fullmatch(
        r"(\.\.pdf|\.\.html|\.\.\.|\.\.|\.guide)[ \t]+exit",
        prompt,
        re.ASCII | re.IGNORECASE,
    )
    if close:
        fmt = {"..pdf": "pdf", "..html": "html"}.get(close[1].lower(), "both")
        key = f"guide-{fmt}-exit"
        return {"id": key, "display": key}
    if prompt in ("..pdf", "..html", "..."):
        view = {"..pdf": "pdf", "..html": "html", "...": "both"}[prompt]
        return {"id": "guide-" + view, "display": "guide-" + view}
    variant = re.fullmatch(
        r"\.ss[ \t]+([a-z0-9-]+)[ \t]+([123])", prompt, re.ASCII | re.IGNORECASE
    )
    if variant and variant[1].lower() in catalog().get("ss", {}):
        key = "ss-" + variant[1].lower() + "-" + variant[2]
        return {"id": key, "display": key}
    prompt = re.sub(
        r"^\.mlab(?=[ \t]|$)", ".mlabs", prompt, flags=re.IGNORECASE | re.ASCII
    )
    if prompt.lower() in (".spindle", ".mlabs"):
        prompt += " home"
    if prompt in ("..", ".. list", ".. all"):
        full = prompt == ".. all"
        return {
            "id": "directory-full" if full else "directory",
            "reply": directory(contents(cards), full),
        }
    if not prompt.startswith("."):
        return None
    match = re.fullmatch(
        r"\.([a-z]+)(?:[ \t]+([a-z0-9-]+))?", prompt, re.ASCII | re.IGNORECASE
    )
    books = contents(cards)
    if not match or match[1].lower() not in books:
        return {
            "id": "directory-help",
            "reply": "Use `..` for the directory or `.dash list` for view controls.",
        }
    family, name = match[1].lower(), (match[2] or "list").lower()
    book = books[family]
    if name == "list":
        return {"id": family + "-list", "reply": listing(family, book)}
    if family == "tts":
        return {"id": "tts-help", "reply": mock_speech.HELP}
    if family == "hi" and name.isdigit():
        name = name.zfill(2)
    if family == "dash" and name == "exit":
        return {"id": "dash-tile", "dash": "tile"}
    if family == "viewer" and name == "exit":
        return {"id": "viewer-reset", "reply": render("viewer", "reset")}
    if family in CONTROLLED and name in CONTROLS:
        return {"id": family + "-" + name, "display": family + "-" + name}
    if name not in book:
        return {
            "id": family + "-help",
            "reply": f"No such fixture. Use `.{family} list` to see the names.",
        }
    item = {"id": family + "-" + name}
    if family == "hi":
        return {**item, "reply": book[name]}
    if family == "card":
        return {"card": name}
    if family in {"game", "ss", "js", "elisp", "img", "spindle", "mlabs"}:
        return {**item, "display": item["id"]}
    if family in {"dash", "langfuse"}:
        return {**item, family: name}

    return {**item, "reply": render(family, name)}
