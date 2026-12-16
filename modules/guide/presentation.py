"""Build an indexed, clickable projection for each partial and completed gamepad input."""

from pathlib import Path
from io import BytesIO
from reportlab.lib.utils import ImageReader
import math

import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from controller_art import art, COLORS, PRESS, draw_cap, Paper, WHITE
from guide_catalog import button_map, commands
from editions import edition
from steam_art import ICE, EMBER
from print_book import ACCENTS, STEAM_ACCENTS, BOLD, FONT, MONO
from previews import LEAF, WINDOW, cards, supported, latest

W, H = 1280, 720
BASE = "#0b1325"
PANEL = "#16243b"
STAGE = "#101d34"
LINE = "#334563"
GRAY = "#b1c2da"
CYAN = "#6fe5f2"
STEAM_COLORS = {
    BASE: "#0d131b",
    PANEL: "#1d2934",
    STAGE: "#15212d",
    LINE: "#354857",
    GRAY: "#b4c5d3",
    CYAN: ICE,
}
GROUPS = dict(zip("↑→←↓Z", ("Work", "Sites", "Play", "Create", "Guide")))
TITLE = dict(
    zip(
        "↑→←↓Z",
        (
            "Workstation",
            "Sites & repositories",
            "Games & screensavers",
            "Creative studio",
            "Quick access",
        ),
    )
)
FORM = dict(zip("↑→←↓Z", ("work", "sites", "play", "create", "guide")))


class Slides:
    def __init__(self, path, data, gallery=None):
        register = pdfmetrics.registerFont
        fonts = Path(reportlab.__file__).parent / "fonts"
        register(TTFont(FONT, str(fonts / "Vera.ttf")))
        register(TTFont(BOLD, str(fonts / "VeraBd.ttf")))
        self.c = canvas.Canvas(
            str(path), pagesize=(W, H), invariant=True, pageCompression=1
        )
        self.layout = edition(data)
        self.colors = STEAM_COLORS if self.layout.steam else {}
        self.accents = STEAM_ACCENTS if self.layout.steam else ACCENTS
        self.c.setTitle(
            f"Stean Deck   /   {self.layout.target.title()}   /   {self.layout.title}"
        )
        self.c.setAuthor("Stean Deck Platform")
        self.c.setSubject("Live button previews and the fixture index")
        self.focus = data["focus"]
        self.data = button_map(data)
        self.photos = {
            name: ImageReader(BytesIO(blob)) for name, blob in (gallery or {}).items()
        }
        # A reviewed branch thumbnail uses the latest approved example in
        # manifest order. The live Viewer may overlay a newer captured window.
        self.best = latest(
            self.data["paths"], {name: i for i, name in enumerate(self.photos)}
        )
        self.pages = self.data["pages"]
        self.family = {c["buttons"]: c for c in data["chapters"]}
        self.rows = {r["buttons"]: r for r in commands(data)}
        self.routes = {item["cmd"]: seq for seq, item in self.rows.items()}
        self.tree = {seq: [] for seq in self.pages}
        for seq in self.pages:
            if seq:
                self.tree[seq[:-1]].append(seq)
        self.forms()

    def box(self, x, y, w, h, fill, r=0):
        self.c.setFillColor(self.colors.get(fill, fill))
        if self.layout.steam and r <= 22:
            r = min(r, 3)
        self.c.roundRect(x, H - y - h, w, h, r, stroke=0, fill=1)

    def txt(self, x, y, s, px=18, color=WHITE, font=FONT, width=W, align="left"):
        sw = pdfmetrics.stringWidth(s, font, px)
        if sw > width + 0.15:
            px *= width / sw
            if px < 13:
                raise ValueError(f"Page {self.n} · label too wide · {s}")
        self.c.setFont(font, px)
        self.c.setFillColor(self.colors.get(color, color))
        {
            "left": self.c.drawString,
            "center": self.c.drawCentredString,
            "right": self.c.drawRightString,
        }[align](x, H - y, s)

    def wrap(self, x, y, s, px, width, limit, color=WHITE, font=FONT):
        while px >= 14:
            lines = []
            for word in s.split():
                if (
                    not lines
                    or pdfmetrics.stringWidth(lines[-1] + " " + word, font, px) > width
                ):
                    lines.append(word)
                else:
                    lines[-1] += " " + word
            if len(lines) <= limit:
                for i, line in enumerate(lines):
                    self.txt(x, y + i * px * 1.24, line, px, color, font, width)
                return
            px -= 1
        raise ValueError(f"Page {self.n} · too many lines · {s}")

    def link(self, seq, x, y, w, h):
        self.c.linkRect(
            "",
            "s" + str(self.pages[seq]),
            (x, H - y - h, x + w, H - y),
            relative=0,
            thickness=0,
        )

    def key(self, x, y, key, size=45):
        draw_cap(self.c, key, x, H - y, size, self.layout)

    def forms(self):
        # Reuse complete diagrams for each real button contour.
        for i, key in enumerate([*PRESS, "Start"]):
            self.c.beginForm("controller" + str(i), -5, -424, 604, 6)
            art(Paper(self.c), key, self.layout)
            self.c.endForm()
        for group in FORM:
            for v in range(9):
                accent = self.accents.get(GROUPS[group], "#c9a4ff")
                self.c.beginForm(FORM[group] + str(v), 0, 0, 480, 200)
                self.c.translate(0, 200 - H)
                self.box(0, 0, 480, 200, BASE, 12)
                for x in range(20, 480, 24):
                    for y in range(19, 190, 24):
                        self.box(x, y, 2, 2, LINE, 1)
                if group == "↑":
                    for i, height in enumerate(
                        [26, 48, 39, 86, 55, 72, 124, 62, 82, 46, 109, 92]
                    ):
                        self.box(
                            52 + (i + v) % 12 * 32,
                            165 - height,
                            19,
                            height,
                            accent if (i + 2 * v) % 7 in (0, 1) else "#467fa0",
                            5,
                        )
                    self.box(35, 169, 410, 3, LINE, 1)
                elif group == "←":
                    for j in range(3):
                        for i in range(7):
                            if (i + j * 3 + v) % (4 + v % 3):
                                self.box(
                                    53 + 55 * i,
                                    30 + 28 * j,
                                    46,
                                    19,
                                    [accent, "#97b5ff", "#ffcb8b"][j],
                                    4,
                                )
                    self.box(61 + v * 27, 166, 118, 10, WHITE, 5)
                    self.box(320 - v * 27, 123, 19, 19, accent, 9)
                    self.box(301 - v * 27, 141, 9, 9, LINE, 4)
                elif group == "↓":
                    for i in range(45):
                        height = 14 + 117 * (
                            0.52 + 0.48 * math.cos(i * (0.22 + v * 0.047) + v)
                        ) * (0.74 + 0.26 * math.sin(i * 0.73 - v))
                        self.box(
                            40 + i * 9,
                            100 - height / 2,
                            5,
                            height,
                            accent if (i + v) % 7 else WHITE,
                            2,
                        )
                elif group == "→":
                    self.box(57, 24, 366, 152, LINE, 9)
                    self.box(61, 53, 358, 119, STAGE, 6)
                    for i, clr in enumerate(("#ffa6a2", "#ffdb80", CYAN)):
                        self.box(70 + i * 15, 33, 9, 9, clr, 4)
                    self.box(78 if v % 2 == 0 else 304, 70, 98, 85, accent, 6)
                    for i, length in enumerate([188, 123, 165, 85]):
                        self.box(
                            198 if v % 2 == 0 else 83,
                            73 + 22 * i,
                            length - v * 4,
                            11,
                            WHITE if i == v % 4 else LINE,
                            4,
                        )
                else:
                    for i, clr in enumerate((CYAN, WHITE, "#c9a4ff", "#ffcb8b")):
                        self.box(122, 35 + 35 * i, 22, 22, clr, 5)
                        self.box(
                            166,
                            39 + 35 * i,
                            202 - (i + v) % 4 * 22,
                            13,
                            WHITE if i == v % 4 else LINE,
                            4,
                        )
                self.c.endForm()

    def preview(self, seq, x, y, w, h):
        self.box(x, y, w, h, BASE, 10)
        if seq in self.best:
            self.c.drawImage(
                self.photos[self.best[seq]],
                x,
                H - y - h,
                width=w,
                height=h,
                preserveAspectRatio=True,
                anchor="c",
            )
            return
        k = min(w / 480, h / 200)
        self.c.saveState()
        self.c.translate(x + (w - 480 * k) / 2, H - y - (h + 200 * k) / 2)
        self.c.scale(k, k)
        self.c.doForm(FORM[seq[0]] + str("ABXY↑→↓←Z".index(seq[-1])))
        self.c.restoreState()

    def title(self, seq):
        if not seq:
            return "Choose a collection"
        if seq in self.rows:
            return self.rows[seq]["cmd"]
        if seq in TITLE:
            return TITLE[seq]
        if seq in self.family:
            return self.family[seq]["name"]
        return self.data["hints"].get(seq, "Next button")

    def side(self, seq):
        self.box(909, 36, 335, 608, PANEL, 22)
        if self.layout.steam:
            self.box(909, 36, 335, 4, ICE)
            self.box(909, 36, 45, 4, EMBER)
        self.txt(
            935,
            73,
            self.layout.title.upper(),
            13.4 if self.layout.steam else 16,
            CYAN,
            BOLD,
            164,
        )
        self.txt(
            1217,
            73,
            f"{self.n:03}  /  {len(self.pages):03}",
            15 if self.layout.steam else 17,
            GRAY,
            MONO,
            align="right",
        )
        self.c.saveState()
        self.c.translate(944.5, H - 88)
        self.c.scale(0.44, 0.44)
        self.c.doForm("controller" + str(PRESS.index(seq[-1]) if seq else len(PRESS)))
        self.c.restoreState()
        self.txt(935, 294, "BUTTONS IN ORDER", 15, GRAY, BOLD)
        for i, key in enumerate(seq):
            self.key(935 + i * 58, 315, key, 46)
        if not seq:
            self.txt(935, 346, "Waiting for input", 21, WHITE, BOLD)
        key = seq[-1:] or "Start"
        self.txt(935, 399, "Last press", 17, GRAY)
        self.txt(1217, 399, self.layout.labels[key], 22, WHITE, BOLD, align="right")
        self.box(935, 425, 282, 2, LINE)
        for i, (key, detail) in enumerate(
            [("L", "Focus left"), ("R", "Focus right"), ("Start", "Reset")]
        ):
            y = 451 + i * 58
            if self.layout.steam:
                self.box(942, y + 2, 69, 34, "#101821", 3)
                if key == "Start":
                    self.txt(976, y + 25, "Menu", 17, ICE, BOLD, align="center")
                else:
                    self.txt(
                        976,
                        y + 25,
                        self.layout.labels[key],
                        19,
                        ICE,
                        BOLD,
                        align="center",
                    )
            elif key == "Start":
                self.box(955, y + 4, 30, 30, COLORS[key], 15)
                self.txt(1026, y + 25, "Start", 19, WHITE, BOLD)
            else:
                self.box(942, y + 2, 58, 34, COLORS[key], 15)
                self.txt(971, y + 25, key, 19, BASE, BOLD, align="center")
            self.txt(
                1110 if key == "Start" and not self.layout.steam else 1026,
                y + 25,
                detail,
                19,
                self.focus.get(key, WHITE),
                FONT,
                190,
            )
        self.link("", 932, 562, 289, 49)

    def choices(self, seq):
        choices = self.tree[seq]
        for child, rows, (x, y, w, h), picture in cards(choices):
            self.box(x, y, w, h, PANEL, 15)
            self.preview(child, *picture)
            name = self.title(child)
            if name.startswith(".card ") and "-" in name:
                name = name.rsplit("-", 1)[-1].title()
            if name.startswith(".tts ") and child in self.rows:
                name = name.split()[1]
            if rows == 3:
                self.key(x + 14, y + h - 52, child[-1], 38)
                self.txt(
                    x + 65,
                    y + h - 26,
                    name,
                    20,
                    WHITE,
                    MONO if child in self.rows else BOLD,
                    w - 78,
                )
            else:
                k = y + h - 70 if rows > 1 else y + 268
                self.key(x + 17, k, child[-1], 45)
                if (
                    child in self.rows
                    and pdfmetrics.stringWidth(name, MONO, 17) <= w - 95
                ):
                    self.txt(x + 77, k + 30, name, 24, WHITE, MONO, w - 95)
                else:
                    self.wrap(
                        x + 77,
                        k + 19,
                        name,
                        22 if len(name) > 14 else 25,
                        w - 95,
                        2,
                        WHITE,
                        MONO if child in self.rows else BOLD,
                    )
                if rows == 1:
                    if child in self.rows:
                        detail = self.rows[child]["title"]
                    elif child in self.family:
                        detail = self.family[child]["summary"]
                    else:
                        detail = "Choose a button to see the next page."
                    self.wrap(x + 20, k + 97, detail, 22, w - 40, 4, GRAY)
            self.link(child, x, y, w, h)

    def selected(self, seq):
        row = self.rows[seq]
        self.box(36, 146, 850, 498, PANEL, 19)
        if supported(row["path"]):
            self.preview(seq, *WINDOW)
            self.txt(611, 196, "FIXTURE SELECTED", 16, self.accent, BOLD)
            self.wrap(611, 243, row["title"], 25, 252, 5, WHITE, BOLD)
            self.box(611, 398, 250, 1, LINE)
            family = row["path"].split("/")[0]
            actions = []
            if family == "guide":
                actions = [("Close", ".." + row["path"].split("/")[1] + " exit")]
            elif family != "dash":
                actions = [
                    ("Return to window", f".{family} focus"),
                    ("Close window", f".{family} exit"),
                ]
            if row["role"]:
                self.txt(611, 389, row["role"].upper() + " ONLY", 16, "#ffca87", BOLD)
            if not actions:
                self.wrap(
                    611,
                    451,
                    "Switch workspaces with Alt and a number from 1 to 4.",
                    19,
                    248,
                    5,
                    GRAY,
                )
            for i, (label, command) in enumerate(actions):
                buttons = self.routes[command]
                top = 412 + i * 108
                self.txt(611, top + 14, label, 16, GRAY, BOLD)
                self.txt(611, top + 42, command, 21, WHITE, MONO, 250)
                for j, key in enumerate(buttons):
                    self.key(611 + j * 42, top + 55, key, 34)
                self.link(buttons, 605, top - 4, 258, 99)
            return
        self.preview(seq, *LEAF)
        self.txt(65, 482, "FIXTURE SELECTED", 17, self.accent, BOLD)
        if row["role"]:
            self.txt(
                856,
                482,
                row["role"].upper() + " ONLY",
                16,
                "#ffca87",
                BOLD,
                align="right",
            )
        self.wrap(65, 535, row["title"], 29, 788, 3, WHITE, BOLD)

    def page(self, seq):
        self.n = self.pages[seq]
        dest = "s" + str(self.n)
        self.c.bookmarkPage(dest)
        self.c.addOutlineEntry(
            f"{self.n:03}  {self.title(seq)}", dest, len(seq), closed=len(seq) > 0
        )
        group = GROUPS.get(seq[:1], "Collections")
        self.accent = self.accents.get(group, CYAN)
        self.box(0, 0, W, H, BASE)
        if self.layout.steam:
            self.box(0, 0, 13, H, LINE)
            self.box(0, 0, 13, 128, EMBER)
            self.box(36, 42, 9, 11, EMBER)
            self.box(30, 661, 1208, 1, LINE)
        else:
            self.box(36, 40, 9, 19, self.accent, 3)
        chapter = self.family.get(seq[:2])
        section = "    /    ." + chapter["key"] if chapter else ""
        self.txt(
            57,
            56,
            self.layout.target.upper() + "    /    " + group.upper() + section,
            17,
            self.accent,
            BOLD,
        )
        self.txt(
            886,
            56,
            "STEAM DECK    /    VIEW OPENS GUIDE"
            if self.layout.steam
            else "STEAN DECK    /    FIXTURE PREVIEWS",
            14,
            GRAY,
            BOLD,
            align="right",
        )
        self.txt(
            36, 115, self.title(seq), 45, WHITE, MONO if seq in self.rows else BOLD, 850
        )
        self.side(seq)
        if seq in self.rows:
            self.selected(seq)
        else:
            self.choices(seq)
        self.txt(38, 690, "HOME", 16, CYAN, BOLD)
        self.link("", 30, 659, 90, 54)
        if seq:
            self.txt(146, 690, "BACK", 16, CYAN, BOLD)
            self.link(seq[:-1], 126, 659, 94, 54)
        if seq in self.rows:
            url = self.layout.url + self.rows[seq]["path"]
            self.txt(1242, 690, url, 18, CYAN, MONO, 986, "right")
            self.c.linkURL(url, (254, 10, 1248, 59), relative=0, thickness=0)
        else:
            self.txt(
                1242,
                690,
                f"Press in order or click a card.   ·   {self.layout.left} and {self.layout.right} change focus only.",
                17,
                GRAY,
                align="right",
            )
        self.c.showPage()

    def build(self):
        for seq in self.pages:
            self.page(seq)
        self.c.save()
        return len(self.pages)
