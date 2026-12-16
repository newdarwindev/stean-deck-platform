"""One selector tree with hardware-specific legends for the website, print and terminal."""

from pathlib import Path
from editions import STRIX, EDITIONS, edition
import re
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent / "telemetry"))

sys.path.insert(0, str(BASE.parent / "desktop/viewer"))
from tones import ACCENT

import mock_dash
from mock_display import CONTROLLED
from mock_llm import FIXTURES
from mock_prompts import SYNOPSIS, contents, GROUPS
from mock_sources import entries

# L and R are always focus hints. Start clears a partial selection.
DIRECTIONS = "↑→←↓"
SLOTS = "ABXY↑→↓←"
FACES = SLOTS[:4]
Z_MENU = [
    ("..", "Browse families"),
    (".. all", "Print every fixture table"),
    ("..pdf", "Open this book"),
    ("..html", "Open the interactive map"),
    ("...", "Open both guides"),
    ("hi", "Cycle through greetings"),
]

# Named groups keep established combinations stable when the source directory
# changes. The builder refuses to skip a command or silently reuse a sequence.
CHAPTERS = {
    "dash": (
        "Guest desktop",
        "Select a guest first. Some workspaces have a role label.",
        [
            ("Workspaces", "status home next prev focus tile resources"),
            ("Console", "agents activity wide agent-full"),
            ("Left monitors", "kiosk controls desk portal usage report"),
            ("Left applications", "native traces sessions board"),
            ("Right operations", "overview k9s docker podman host storage"),
            ("Right activity", "logs repos kpi"),
        ],
    ),
    "viewer": (
        "Ubuntu Viewer",
        "Copy the answer into the Viewer terminal. Setup runs at login.",
        [
            (
                "Setup and inspection",
                "install status geometry panes services display help uninstall",
            ),
            (
                "Desktop widths",
                "reset balanced swap unswap left-wide right-wide grow-left grow-right",
            ),
            (
                "Focus and height",
                "desktop-left desktop-right terminal normal-height bigger-shell smaller-shell shell-room screen-room",
            ),
            (
                "SSH Workbench",
                "pane-left pane-right next-pane zoom-left zoom-right toggle-zoom unzoom even-panes",
            ),
        ],
    ),
    "sh": (
        "Local diagnostics",
        "Read the shell command first, then run it locally in the guest.",
        [
            ("Interfaces", "links drops mtu traffic queues"),
            ("Connections", "tcp udp sockets loopback resolver"),
            ("Runtime", "model ready pressure slots services"),
            ("Docker", "docker docker-load docker-health docker-space"),
            ("Rootless Podman", "podman podman-load podman-health podman-space"),
            ("Kubernetes", "nodes pods restarts claims queue source k3s"),
        ],
    ),
    "langfuse": (
        "Langfuse reports",
        "Each query reads a bounded sample. Check the scope and timestamp in the reply.",
        [
            (
                "Connection and projects",
                "summary health ready environments diagnostics archive",
            ),
            ("Trace structure", "traces sessions roots generations spans tools links"),
            ("Response quality", "errors warnings latency ttft tool-time"),
            ("Tokens and cost", "tokens input output pricing cost models"),
            ("Traffic", "recent hour coverage pending mix freshness"),
        ],
    ),
    "spindle": (
        "Runspindle",
        "Open a published page in this guest. Use .spindle exit to close it.",
        [
            (
                "How it works",
                "home workflow evidence business examples details example verified",
            ),
            (
                "Explore",
                "next sources portfolio workflows bakery bookkeeper invoices staffing",
            ),
            (
                "Case studies",
                "returns produce contract provenance bloomberg research method case",
            ),
            (
                "Prototypes",
                "search gallery assets prototype handoff sequence proof teams",
            ),
        ],
    ),
    "mlabs": (
        "Meeting Lab",
        "Open a page in this guest. The shorter .mlab prefix works too.",
        [
            ("Product tour", "home call release workspaces cases teach stack status"),
            ("Use cases", "pilot teams scenarios signoff training support demo scope"),
            ("Adoption", "proof fit details example verified next sources handoff"),
            (
                "Rehearsals",
                "sequence evidence rehearse steps results lima stean studio",
            ),
        ],
    ),
    "gh": (
        "GitHub CLI",
        "Review the command. Pass OWNER/REPO in a shell where gh is signed in.",
        [
            (
                "About the repository",
                "summary branch license origin languages topics features merge",
            ),
            ("History", "activity size stars branches tags commits tree readme"),
            ("Issues", "labels milestones issues resolved unassigned triage"),
            (
                "Reviews and releases",
                "pulls review changes merged releases assets forks templates",
            ),
        ],
    ),
    "gha": (
        "GitHub Actions",
        "Review each manual workflow before saving it under .github/workflows.",
        [
            ("Test environments", "test mac python shell json jsonl profiles receipt"),
            (
                "Source checks",
                "source diff history inventory collisions size manifests digest",
            ),
            (
                "Workstation",
                "display workbench inputs codex mock metrics health storage",
            ),
            (
                "Operations",
                "recovery deploy workloads runners observability fixture-docs",
            ),
        ],
    ),
    "game": (
        "Linux arcade",
        "The guest fetches verified packages on first use. Homebrew ROMs include licenses.",
        [
            ("Terminal puzzles", "2048 bastet greed nsnake nudoku"),
            (
                "Terminal adventures",
                "tty-solitaire moon-buggy chroma-curses nbsdgames cavezofphear",
            ),
            ("2D board games", "xjump xvier xshisen xsol xmahjongg"),
            ("2D action and cards", "xonix xskat xdemineur xpat2 lbreakouthd"),
            ("OpenGL challenges", "gltron billard-gl briquolo brutalchess phlipple"),
            ("OpenGL sports", "sdl-ball neverball neverputt pong2 pinball"),
            ("Homebrew cartridges", "falling flooder tiles"),
        ],
    ),
    "ss": (
        "Screensavers",
        "Pick A, B or X at the end for versions 1, 2 or 3. The number defaults to 1.",
        [
            ("Motion in space", "orbits galaxies coils fields space"),
            ("Puzzles and machines", "labyrinths gears cubes puzzles structures"),
            ("Geometry", "fractals knots curves surfaces shapes"),
            ("Light and glass", "iris optics lights glass disks"),
            ("Flow and weather", "flow ripples flakes fireworks circles"),
            ("Living patterns", "reef ants cells swarms tiles"),
        ],
    ),
    "js": (
        "Single-page games",
        "Use the arrows or the on-screen controls. Space starts, P pauses and R restarts.",
        [
            ("Flight", "orchard harbor canyon comets tide"),
            ("Timing", "signal soundings lock docks stride"),
            ("Switches", "sunroom ripple relay loom prism"),
            ("Routes", "post lantern frost tolls twin"),
            ("Melodies", "chorus reprise mirror turn quiet"),
            ("Patterns", "stargaze bloom mosaic odd bridges"),
        ],
    ),
    "elisp": (
        "Emacs arcade",
        "Use the arrows or hjkl. Space selects, u undoes, r restarts and q closes.",
        [
            ("Letters", "press prefix seam wheels duet"),
            ("Measure and pour", "tea ink dye oasis mill"),
            ("Arithmetic", "sum product balance bits digits"),
            ("Weaving", "kite pine hearth arc note"),
            ("Strategy", "stones reverse hops squares copper"),
            ("Paths", "snake caves keys echo portal"),
        ],
    ),
    "img": (
        "Image gallery",
        "The gallery includes each prompt. Use the arrow keys to browse and Esc to close.",
        [
            ("Animated worlds", "pilot night-train seaside rider garden lanterns"),
            ("Illustrated scenes", "tea shuttle stag observatory watch brewer"),
            (
                "Technical plates",
                "bridge console glasshouse rover music-box lighthouse",
            ),
            ("Data diagrams", "topology trace phases rail values spectrum"),
            ("Interface studies", "mix forecast orbit reading journey patches"),
        ],
    ),
    "tts": (
        "Speech and music",
        "Replace the example with speech or a music description. Up to 240 characters. Plays on Strix.",
        [
            (
                "CPU languages",
                "english georgian russian german spanish french italian polish",
            ),
            ("CPU voices", "slt rms awb kal16"),
            ("Kokoro US voices I", "heart bella alloy kore nicole nova river sarah"),
            ("Kokoro US voices II", "sky adam echo liam michael puck"),
            ("Kokoro UK voices", "emma lily george lewis"),
            ("Piper", "thorsten siwis lj"),
            ("Instrumental music", "music music-flex music-sft"),
        ],
    ),
    "hi": (
        "Greetings",
        "Type hi for a rotating greeting or choose a number for a specific reply.",
        [
            (title, " ".join(f"{n:02}" for n in range(1 + i * 5, 6 + i * 5)))
            for i, title in enumerate(
                [
                    "First visit",
                    "Night desk",
                    "Arcade break",
                    "Greenhouse",
                    "Reading room",
                    "Last stop",
                ]
            )
        ],
    ),
    "card": (
        "Exhibit cards",
        "Pick an exhibit, then a location. Each card runs one recorded tool exchange.",
        [
            (
                title.title(),
                " ".join(
                    title + "-" + site
                    for site in (
                        "attic",
                        "pier",
                        "garden",
                        "studio",
                        "arcade",
                        "library",
                        "greenhouse",
                        "ferry",
                    )
                ),
            )
            for title in (
                "starlight",
                "jellyfish",
                "mushroom",
                "pinball",
                "penguin",
                "bubble",
                "birdsong",
                "theater",
                "planet",
                "puzzle",
                "robot",
                "kites",
            )
        ],
    ),
}


def detail(family, name, title):
    if family == "langfuse" and name in ("diagnostics", "archive"):
        return "LEFT · " + title
    if family == "hi":
        return " ".join("".join(c for c in title if ord(c) < 256 or c == "’").split())
    return title


GUIDE_URL = STRIX.url
SHORTCUT_PATHS = {
    "..": "guide/directory",
    ".. all": "guide/tables",
    "..pdf": "guide/pdf",
    "..html": "guide/html",
    "...": "guide/both",
    "hi": "hi/next",
    "..pdf exit": "guide/close-pdf",
    "..html exit": "guide/close-html",
    "... exit": "guide/close-both",
}


def fixture_path(cmd):
    """A public name independent of page, controller sequence and sample speech."""
    if cmd in SHORTCUT_PATHS:
        return SHORTCUT_PATHS[cmd]
    fields = cmd.removeprefix(".").split()
    if fields[:1] == ["tts"]:
        fields = fields[:2]
    name = "/".join(fields)
    if not re.fullmatch(r"[a-z]+/[a-z0-9-]+(?:/[1-3])?", name):
        raise ValueError("Invalid fixture name")
    return name


def map_data(target="strix"):
    books = contents(FIXTURES)
    used = set()

    def item(cmd, route, title, family="", name=""):
        if not route or any(c not in SLOTS + "Z" for c in route):
            raise ValueError(cmd)
        if any(route.startswith(prior) or prior.startswith(route) for prior in used):
            raise ValueError("Ambiguous combination for " + cmd)
        used.add(route)
        role = ""
        if family == "dash":
            role = (
                "left"
                if name in mock_dash.LEFT
                else "right"
                if name in mock_dash.RIGHT
                else ""
            )
        if family == "langfuse" and name in ("diagnostics", "archive"):
            role = "left"
        example = cmd
        if family == "tts" and name != "list":
            example += (
                " Warm jazz"
                if entries("tts")[name]["engine"] == "acestep"
                else " Hello"
            )
        return dict(
            cmd=example,
            buttons=route,
            title=title,
            role=role,
            path=fixture_path(example),
        )

    shortcut = [
        item(cmd, "Z" + SLOTS[i], label) for i, (cmd, label) in enumerate(Z_MENU)
    ]
    shortcut.extend(
        item(cmd, "Z↓" + button, label)
        for cmd, button, label in (
            ("..pdf exit", "A", "Close the PDF"),
            ("..html exit", "B", "Close the interactive map"),
            ("... exit", "X", "Close both guides"),
        )
    )
    chapters = []
    for direction, (group, keys) in zip(DIRECTIONS, GROUPS):
        for face, family in zip(FACES, keys):
            prefix = direction + face
            name, tip, sections = CHAPTERS[family]
            seen = []
            menu = item(f".{family} list", prefix + "Z", f"List .{family} fixtures")
            controls = []
            if family in CONTROLLED:
                controls = [
                    item(f".{family} " + cmd, prefix + "←" + button, label)
                    for cmd, button, label in (
                        ("focus", "A", "Return to the window"),
                        ("exit", "B", "Request a normal close"),
                    )
                ]
            elif family in ("dash", "viewer"):
                label = (
                    "Restore both dashboard tiles"
                    if family == "dash"
                    else "Copy the Viewer reset command"
                )
                controls = [item("." + family + " exit", prefix + "←B", label)]
            parts = []
            for i, (label, names) in enumerate(sections):
                code = prefix + (
                    FACES[i // 4] + FACES[i % 4] if family == "card" else SLOTS[i]
                )
                rows = []
                for j, key in enumerate(names.split()):
                    seen.append(key)
                    command = f".{family} {key}"
                    title = detail(family, key, books[family][key])
                    seq = code + SLOTS[j]
                    if family == "ss":
                        for variant, binary in enumerate(
                            entries("ss")[key]["programs"]
                        ):
                            rows.append(
                                item(
                                    command + " " + str(variant + 1),
                                    seq + FACES[variant],
                                    title.split(" · ")[0] + " · " + binary,
                                    family,
                                    key,
                                )
                            )
                    else:
                        rows.append(item(command, seq, title, family, key))
                parts.append(dict(name=label, buttons=code, rows=rows))
            if sorted(seen) != sorted(books[family]):
                raise ValueError("Incomplete chapter ." + family)
            chapters.append(
                dict(
                    key=family,
                    name=name,
                    group=group,
                    buttons=prefix,
                    tip=tip,
                    summary=SYNOPSIS[family],
                    count=len(seen),
                    menu=menu,
                    controls=controls,
                    sections=parts,
                )
            )
    if sorted(c["key"] for c in chapters) != sorted(books) or set(CHAPTERS) != set(
        books
    ):
        raise ValueError("Family map does not match the live catalog")
    return dict(
        controller=EDITIONS[target].public(),
        chapters=chapters,
        focus={"L": ACCENT["left"], "R": ACCENT["right"]},
        shortcuts=shortcut,
        count=sum(map(len, books.values())),
        routes=len(used),
    )


def page_index(bindings):
    """One-based PDF destinations in depth-first button order, including Home."""
    tree = {"": set()}
    for seq in bindings:
        for i, key in enumerate(seq):
            tree.setdefault(seq[:i], set()).add(key)
            tree.setdefault(seq[: i + 1], set())
    pages = {}

    def visit(seq):
        pages[seq] = len(pages) + 1
        for key in SLOTS + "Z" if seq else DIRECTIONS + "Z":
            if key in tree[seq]:
                visit(seq + key)

    visit("")
    if set(tree) != set(pages):
        raise ValueError("No presentation page for a button")
    return pages


def button_map(data):
    hints = {"Z": "Guide", "Z↓": "Close guides"}
    for chapter in data["chapters"]:
        family = chapter["buttons"]
        hints[family[0]] = chapter["group"]
        hints[family] = "." + chapter["key"]
        for part in chapter["sections"]:
            hints[part["buttons"]] = part["name"]
            if chapter["key"] == "card":
                prefix = part["buttons"][:-1]
                hints.setdefault(prefix, part["name"] + " …")
            if chapter["key"] == "ss":
                for row in part["rows"]:
                    hints[row["buttons"][:-1]] = row["cmd"].split()[1]
        if chapter["controls"]:
            hints[family + "←"] = "Window"
    bindings = {row["buttons"]: row["cmd"] for row in commands(data)}
    paths = {r["buttons"]: r["path"] for r in commands(data)}
    if len(set(paths.values())) != len(bindings):
        raise ValueError("Duplicate fixture permalink")
    return dict(
        version=1,
        bindings=bindings,
        pages=page_index(bindings),
        hints=hints,
        paths=paths,
        url=edition(data).url,
        controller=data["controller"],
    )


def commands(data):
    yield from data["shortcuts"]
    for chapter in data["chapters"]:
        yield chapter["menu"]
        yield from chapter["controls"]
        for section in chapter["sections"]:
            yield from section["rows"]
