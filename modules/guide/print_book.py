"""A bookmarked vector handbook. Coordinates are points from the top left."""

from pathlib import Path

import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from editions import edition
from steam_art import ICE, EMBER
from controller_art import art, Paper, draw_cap, DARK, WHITE

FONT = "Deck"
BOLD = "DeckBold"
MONO = "Courier-Bold"
MUTED = "#465a72"
TINT = "#eaf2fb"
INK = "#16263b"
H, W = A4[1], A4[0]
GUTTER = 32
INNER = W - 2 * GUTTER
ACCENTS = {
    "Work": "#82e8ef",
    "Sites": "#c5b6ff",
    "Play": "#92e6b9",
    "Create": "#ffca87",
}

# Steam's field guide uses sharp graphite dividers, blue and orange tabs.
STEAM_ACCENTS = {
    "Work": "#6bc7ff",
    "Sites": "#93e5e0",
    "Play": "#ffae75",
    "Create": "#b9c9ff",
}
STEAM_PAPER = {
    DARK: "#121b25",
    TINT: "#e7edf2",
    INK: "#14202c",
    MUTED: "#414e58",
    "#00627a": "#085c95",
    "#86e3eb": ICE,
    "#dbe6f2": "#d6dfe6",
}


def paginate(chapter):
    """Fit whole topics without splitting a selector tree across pages."""
    pages = []
    group = []
    for part in chapter["sections"]:
        candidate = group + [part]
        count = sum(len(g["rows"]) for g in candidate)
        if (
            len(candidate) > 3
            or count * 30 + len(candidate) * 37 > 586
            or (chapter["key"] == "hi" and len(candidate) > 2)
        ):
            pages.append(group)
            group = []
        group.append(part)
    if group:
        pages.append(group)
    return pages


class Book:
    def __init__(self, file, data):
        font_dir = Path(reportlab.__file__).parent / "fonts"
        for name, font in [(FONT, "Vera.ttf"), (BOLD, "VeraBd.ttf")]:
            pdfmetrics.registerFont(TTFont(name, str(font_dir / font)))
        self.c = canvas.Canvas(
            str(file), pagesize=A4, pageCompression=1, invariant=True
        )
        self.layout = edition(data)
        self.colors = STEAM_PAPER if self.layout.steam else {}
        self.accents = STEAM_ACCENTS if self.layout.steam else ACCENTS
        self.c.setTitle(f"Stean Deck  /  {self.layout.target.title()} fixture guide")
        self.c.setAuthor("Stean Deck Platform")
        self.c.setSubject(
            f"{data['count']} fixtures and a {self.layout.title} button map"
        )
        self.data = data
        self.n = 0
        self.pages = {c["key"]: paginate(c) for c in data["chapters"]}
        self.total = 3 + sum(map(len, self.pages.values()))

    def rect(self, x, y, w, h, color, r=0):
        self.c.setFillColor(self.colors.get(color, color))
        self.c.roundRect(
            x, H - y - h, w, h, min(r, 2) if self.layout.steam else r, stroke=0, fill=1
        )

    def label(self, x, y, text, size=10, font=FONT, color=INK, align="left", maxw=None):
        width = pdfmetrics.stringWidth(text, font, size)
        if maxw is not None and width > maxw + 0.2:
            raise ValueError(
                f"Overwide label on page {self.n} ({width:.0f} > {maxw:.0f}) · {text}"
            )
        self.c.setFillColor(self.colors.get(color, color))
        self.c.setFont(font, size)
        fn = {
            "left": self.c.drawString,
            "right": self.c.drawRightString,
            "center": self.c.drawCentredString,
        }[align]
        fn(x, H - y, text)

    def lines(self, x, y, text, w, size, leading, limit=2, **kwargs):
        line = ""
        rows = []
        for word in text.split():
            if (
                pdfmetrics.stringWidth(
                    (line + " " + word).strip(), kwargs.get("font", FONT), size
                )
                > w
            ):
                rows.append(line)
                line = ""
            line = (line + " " + word).strip()
        rows.append(line)
        if len(rows) > limit:
            raise ValueError(f"Overlong text on page {self.n} · {text}")
        for i, row in enumerate(rows):
            self.label(x, y + i * leading, row, size, maxw=w, **kwargs)
        return len(rows)

    def sequence(self, x, y, route, size=17, gap=4):
        for key in route:
            draw_cap(self.c, key, x, H - y, size, self.layout)
            x += size + gap
        return x

    def permalink(self, item, x, y, w, h):
        self.c.linkURL(
            self.layout.url + item["path"],
            (x, H - y - h, x + w, H - y),
            relative=0,
            thickness=0,
        )

    def link(self, dest, x, y, w, h):
        self.c.linkRect("", dest, (x, H - y - h, x + w, H - y), relative=0, thickness=0)

    def start(self, ref, name, level=0):
        self.n += 1
        self.c.bookmarkPage(ref)
        self.c.addOutlineEntry(name, ref, level=level, closed=True)
        self.rect(0, 0, W, H, "#ffffff")

    def end(self):
        self.rect(32, 793, INNER, 1, "#c7d7e9")
        self.label(
            32,
            815,
            self.layout.target.upper() + "    /    FAMILY INDEX",
            8,
            BOLD,
            MUTED,
        )
        self.link("index", 32, 797, 174, 30)
        self.label(
            W / 2,
            815,
            f"{self.layout.left}   Left     {self.layout.right}   Right     {self.layout.quick}   Guide     {self.layout.reset}   Reset",
            8,
            FONT,
            MUTED,
            "center",
        )
        self.label(
            W - 32,
            815,
            f"{self.n:02}    /    {self.total:02}",
            8.5,
            BOLD,
            MUTED,
            "right",
        )
        self.c.showPage()

    def steam_cover(self):
        # Printed field guide with a labelled, full-width control plate.
        self.rect(0, 0, W, 439, DARK)
        self.rect(0, 0, 12, 439, ICE)
        self.rect(32, 26, 85, 22, ICE)
        self.label(74, 41, "BAZZITE", 10, BOLD, DARK, "center")
        self.label(127, 41, "STEAN DECK    /    STEAM CONTROLLER", 10, BOLD, WHITE)
        self.label(32, 98, "Fixture guide", 39, BOLD, WHITE)
        self.label(
            34,
            124,
            f"Steam Deck   /   {self.data['routes']} sequences   /   {self.data['count']} named fixtures",
            11,
            FONT,
            ICE,
        )
        for i, (key, action) in enumerate(
            (
                (self.layout.quick, "Directory"),
                (self.layout.reset, "Reset"),
                ("L1", "Left pane"),
                ("R1", "Right pane"),
            )
        ):
            x = 34
            y = 170 + i * 58
            self.rect(x, y, 3, 35, ICE if i else EMBER)
            self.sequence(x + 10, y + 3, [["Z"], ["Start"], ["L"], ["R"]][i], 25)
            self.label(x + 44, y + 13, key, 12, BOLD, WHITE)
            self.label(x + 44, y + 30, action, 9.7, FONT, "#ccdae5")
        self.c.saveState()
        self.c.translate(181, H - 140)
        self.c.scale(0.621, 0.621)
        art(Paper(self.c), layout=self.layout)
        self.c.restoreState()
        self.label(33, 417, "D-PAD    /    A  B  X  Y    /    VIEW", 10, BOLD, EMBER)
        self.label(W - 32, 417, "Press the buttons in order.", 10, BOLD, WHITE, "right")

    def cube_cover(self):
        self.rect(0, 0, W, 435, DARK)
        self.rect(34, 39, 8, 8, "#6fe7de", 2)
        self.label(50, 47, "STEAN DECK    /    STRIX WORKSTATION", 9, BOLD, "#9fe6e9")
        self.label(32, 108, "Fixture guide", 44, BOLD, WHITE)
        self.label(
            34,
            137,
            f"{self.data['count']} named fixtures    /    16 families    /    {self.data['routes']} button sequences",
            12,
            FONT,
            "#c0d3e6",
        )
        self.c.saveState()
        self.c.translate((W - 330) / 2, H - 156)
        self.c.scale(0.55, 0.55)
        art(Paper(self.c), layout=self.layout)
        self.c.restoreState()
        self.label(
            W / 2,
            410,
            "GAMECUBE BUTTON MAP     /     PRESS ONE BUTTON AT A TIME",
            9,
            BOLD,
            "#aed4ee",
            "center",
        )

    def cover(self):
        self.start("cover", "Start here")
        if self.layout.steam:
            self.steam_cover()
        else:
            self.cube_cover()
        self.label(32, 480, "Choose a side. Then choose a fixture.", 19, BOLD)
        for j, (key, title, body) in enumerate(
            (
                ("L", "Left", "Click the left SSH pane, or use Alt + Left."),
                ("R", "Right", "Click the right SSH pane, or use Alt + Right."),
            )
        ):
            x = 32 + j * 270
            self.rect(x, 501, 260, 77, TINT, 9)
            self.sequence(x + 12, 514, key, 23)
            self.label(x + 45, 531, title, 13, BOLD)
            self.label(x + 13, 557, body, 9.2, maxw=238)
        self.lines(
            32,
            606,
            f"In the guide, {self.layout.left} and {self.layout.right} mark a side. On the workstation they focus that pane. Complete a sequence at an empty Codex prompt to run it.",
            INNER,
            11,
            16,
            color=MUTED,
        )
        self.rect(32, 651, INNER, 76, DARK, 9)
        self.sequence(48, 677, "←XA" + "A", 24, 6)
        self.label(191, 680, ".js orchard", 15, MONO, WHITE)
        self.label(
            191,
            702,
            "Play   /   Browser games   /   Flight   /   Sky orchard",
            10,
            FONT,
            "#b5cde6",
        )
        self.label(32, 765, "How to select a command  >", 11, BOLD, "#00627a")
        self.link("controls", 32, 739, 236, 41)
        self.label(W - 32, 765, "Browse all families  >", 11, BOLD, "#00627a", "right")
        self.link("index", W - 254, 739, 222, 41)
        self.end()

    def controls(self):
        self.start("controls", "Controls and shortcuts")
        self.rect(0, 0, W, 120, DARK)
        self.label(32, 41, "01    /    CONTROLS", 10, BOLD, "#86e3eb")
        self.label(32, 87, "Reading the map", 28, BOLD, WHITE)
        y = 163
        for keys, heading, explain in (
            (
                "↑→←↓",
                "1   Choose a direction",
                "Up for Work, right for Sites, left for Play and down for Create.",
            ),
            (
                "ABXY",
                "2   Choose a family",
                f"Follow the index on the next page. Press {self.layout.quick} after a family for its list.",
            ),
            (
                "ABXY↑→↓←",
                "3   Pick the topic and entry",
                "Read each row from left to right. Some routes have a fifth button.",
            ),
            (
                "Z",
                "4   Use the command",
                f"Use {self.layout.quick} for the directory. {self.layout.reset} clears your selection.",
            ),
        ):
            self.sequence(32, y - 14, keys, 16, 3)
            self.label(208, y, heading, 12, BOLD)
            self.lines(208, y + 20, explain, 350, 10, 14, color=MUTED)
            y += 72
        self.label(32, 457, "Quick access", 18, BOLD)
        for i, item in enumerate(self.data["shortcuts"]):
            y = 470 + i * 27
            if i % 2 == 0:
                self.rect(32, y, INNER, 27, TINT, 4)
            self.sequence(44, y + 4, item["buttons"], 18)
            self.label(146, y + 17, item["cmd"], 12, MONO)
            self.label(264, y + 17, item["title"], 10, FONT, MUTED)
            self.permalink(item, 32, y, INNER, 27)
        self.lines(
            32,
            739,
            f"Press {self.layout.left} or {self.layout.right} to focus a pane. Press {self.layout.reset} to reset. Paste .viewer commands into the local Ubuntu Viewer terminal.",
            INNER,
            10.5,
            15,
            3,
            color=MUTED,
        )
        self.end()

    def index(self):
        self.start("index", "Family index")
        self.rect(0, 0, W, 116, DARK)
        self.label(32, 42, "02    /    ALL FAMILIES", 10, BOLD, "#86e3eb")
        self.label(32, 86, "Pick a direction", 28, BOLD, WHITE)
        page = 4
        for i, c in enumerate(self.data["chapters"]):
            y = 132 + i * 39 + (i // 4) * 8
            if i % 4 == 0:
                self.rect(32, y + 1, 66, 151, self.accents[c["group"]], 6)
                self.label(65, y + 80, c["group"], 10, BOLD, INK, "center")
            self.sequence(111, y + 10, c["buttons"], 18)
            self.label(169, y + 23, "." + c["key"], 11, MONO)
            self.label(267, y + 23, c["name"], 10.5, BOLD, maxw=198)
            self.label(488, y + 23, str(c["count"]), 9, FONT, MUTED, "right")
            self.label(W - 36, y + 23, f"p. {page:02}", 10, BOLD, "#00627a", "right")
            self.link(c["key"], 101, y, 460, 38)
            if i % 4 != 3:
                self.rect(108, y + 37, 450, 0.65, "#dbe6f2")
            page += len(self.pages[c["key"]])
        self.end()

    def chapter(self, c):
        key = c["key"]
        pages = self.pages[key]
        accent = self.accents[c["group"]]
        for num, sections in enumerate(pages):
            ref = key if num == 0 else key + "-" + str(num + 1)
            title = (
                "." + key + "   /   " + c["name"]
                if not num
                else "  /  ".join(s["name"] for s in sections)
            )
            self.start(ref, title, level=int(num > 0))
            self.rect(0, 0, W, 125, DARK)
            self.rect(0, 0, W, 5, accent)
            self.label(
                32,
                32,
                f"{c['group'].upper()}     /     .{key}     /     {c['count']} FIXTURES",
                10,
                BOLD,
                accent,
            )
            self.label(32, 69, c["name"], 24, BOLD, WHITE)
            self.lines(32, 94, c["tip"], INNER, 10.2, 14, color="#d6e5f9")
            self.sequence(W - 87, 27, c["buttons"], 25, 5)
            self.label(
                W - 32, 71, f"Page {num + 1} of {len(pages)}", 9, FONT, WHITE, "right"
            )
            n = sum(len(s["rows"]) for s in sections)
            row_height = min(60, (592 - 36 * len(sections)) / n)
            y = 139
            for section in sections:
                self.rect(32, y, INNER, 28, TINT, 5)
                self.sequence(42, y + 5, section["buttons"], 18, 4)
                self.label(151, y + 19, section["name"], 11, BOLD, INK, maxw=241)
                self.label(
                    W - 43, y + 18, "CLICK A ROW FOR THE GUIDE", 8, BOLD, MUTED, "right"
                )
                y += 30
                for item in section["rows"]:
                    size = 16 if row_height < 40 else 18
                    self.sequence(
                        42, y + (row_height - size) / 2, item["buttons"], size, 3
                    )
                    self.label(
                        151,
                        y + row_height / 2 + 3.5,
                        item["cmd"],
                        10.4,
                        MONO,
                        INK,
                        maxw=170,
                    )
                    self.permalink(item, 32, y, INNER, row_height)
                    title = item["title"]
                    multi = pdfmetrics.stringWidth(title, FONT, 9.4) > 230
                    self.lines(
                        325,
                        y
                        + row_height / 2
                        + (3.5 if not multi else -2.2 if key != "hi" else -8),
                        title,
                        230,
                        9.4,
                        11.4,
                        3 if key == "hi" else 2,
                        color=MUTED,
                    )
                    self.rect(42, y + row_height - 1, INNER - 19, 0.6, "#dbe6f2")
                    y += row_height
                y += 6
            self.rect(32, 745, INNER, 35, DARK, 7)
            self.permalink(c["menu"], 39, 745, 172, 35)
            self.sequence(44, 754, c["menu"]["buttons"], 16, 3)
            self.label(108, 767, c["menu"]["cmd"], 9.5, MONO, WHITE)
            for i, ctrl in enumerate(c["controls"]):
                x = 216 + i * 176
                self.permalink(ctrl, x, 745, 173, 35)
                self.sequence(x, 754, ctrl["buttons"], 16, 3)
                self.label(x + 82, 767, ctrl["cmd"], 9.4, MONO, WHITE)
            if not c["controls"]:
                self.label(
                    W - 43,
                    767,
                    "Type .. to see every family in Codex",
                    9.4,
                    FONT,
                    "#c6dbf2",
                    "right",
                )
            self.end()

    def build(self):
        self.cover()
        self.controls()
        self.index()
        for chapter in self.data["chapters"]:
            self.chapter(chapter)
        if self.n != self.total:
            raise ValueError("Page count mismatch")
        self.c.save()
        return self.total
