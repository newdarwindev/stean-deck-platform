"""Original vector button shapes for the drawing, selectors and printed button rows."""

from html import escape
from editions import STRIX
import steam_art

DARK = "#101c32"
WHITE = "#f4f9ff"
SILVER = "#d2d1cf"
COLORS = {
    "A": "#21c3ab",
    "B": "#ff5555",
    "X": SILVER,
    "Y": SILVER,
    "Z": "#ae92f6",
    "L": SILVER,
    "R": SILVER,
    "Start": SILVER,
}
DIRECTION = "↑→↓←"
NAMES = dict(zip(DIRECTION, ("Up", "Right", "Down", "Left")))
PRESS = "ABXYZ" + DIRECTION
# Logical left, top, width, height of each key. X wraps the right of A,
# Y wraps the top, and the smaller red B sits below and to the left.
KEYS = {
    "A": (449, 117, 74, 74),
    "B": (392, 166, 47, 47),
    "Y": (433, 64, 74, 46),
    "X": (530, 104, 46, 74),
    "Start": (284, 138, 32, 32),
    "Z": (467, 22, 86, 34),
    "L": (108, 0, 99, 39),
    "R": (393, 0, 99, 39),
    "↑": (181, 234, 30, 31),
    "→": (211, 265, 31, 30),
    "↓": (181, 295, 30, 31),
    "←": (150, 265, 31, 30),
}

# Unit-square cubics let us use the identical contour at any size.
CURVES = {
    "X": "M 6 28 C -8 11 16 -3 49 1 C 82 5 100 39 99 69 C 99 91 81 100 55 99 C 29 99 21 89 22 72 C 23 52 19 40 6 28 Z",
    "Y": "M 2 47 C 10 15 38 0 71 1 C 92 1 101 17 99 44 C 97 70 87 77 70 77 C 52 76 40 81 27 95 C 11 109 -6 80 2 47 Z",
    "Z": "M 1 34 C 3 8 15 1 34 1 C 55 1 80 6 92 25 C 104 44 102 87 87 98 L 11 98 C 1 98 0 70 1 34 Z",
}


def triangle(key, x, y, r):
    i = DIRECTION.index(key)
    points = []
    for u, v in [(0, -1), (0.94, 0.72), (-0.94, 0.72)]:
        for _ in range(i):
            u, v = -v, u
        points.append((x + r * u, y + r * v))
    return points


def shape(s, key, x, y, w, h, color):
    if key in CURVES:
        values = []
        coord = 0
        for token in CURVES[key].split():
            if token in ("M", "C", "L", "Z"):
                values.append(token)
            else:
                pos, extent = ((x, w), (y, h))[coord % 2]
                values.append(f"{pos + float(token) * extent / 100:.3f}")
                coord += 1
        s.path(" ".join(values), color)
    elif key in ("A", "B", "Start"):
        s.circle(x + w / 2, y + h / 2, w / 2, color)
    else:
        s.rect(x, y, w, h, min(w, h) * (0.18 if key in DIRECTION else 0.40), color)


def glyph(s, key, x, y, w, h, size):
    if key in DIRECTION:
        s.arrow(key, x + w / 2, y + h / 2, size * 0.49, DARK)
    elif key != "Start":
        cx, cy = {"X": (0.57, 0.54), "Y": (0.48, 0.46)}.get(key, (0.50, 0.50))
        s.label(x + w * cx, y + h * cy, key, size, DARK)


def cap(s, key, size, layout=STRIX):
    """Readable small silhouettes. Never rely on colour alone."""
    if layout.steam:
        return steam_art.cap(s, key, size)
    w, h = {
        "B": (0.85, 0.85),
        "Y": (1, 0.77),
        "X": (0.77, 1),
        "Z": (1, 0.75),
        "L": (1, 0.83),
        "R": (1, 0.83),
    }.get(key, (1, 1))
    w *= size
    h *= size
    x, y = (size - w) / 2, (size - h) / 2
    shape(s, key, x, y, w, h, COLORS.get(key, SILVER))
    glyph(s, key, x, y, w, h, size * (0.59 if key in "ALR" + DIRECTION else 0.495))


def draw_cap(c, key, x, y, size, layout=STRIX):
    """Use one unit form per key even in the 800+ page edition."""
    form = layout.controller + "key" + str([*PRESS, "L", "R", "Start"].index(key))
    if not c.hasForm(form):
        c.beginForm(form, -1, -101, 101, 1)
        cap(Paper(c), key, 100, layout)
        c.endForm()
    c.saveState()
    c.translate(x, y)
    c.scale(size / 100, size / 100)
    c.doForm(form)
    c.restoreState()


def art(s, pressed=None, layout=STRIX):
    if layout.steam:
        return steam_art.art(s, pressed)

    def button(key):
        x, y, w, h = KEYS[key]
        s.begin(key)

        def outline(d, color, drop=0):
            shape(s, key, x - d, y - d + drop, w + 2 * d, h + 2 * d, color)

        if key == pressed:
            outline(11, DARK)
            outline(8, "#ffffff")
        if key not in DIRECTION:
            outline(3, "#23243d", 2)
            outline(
                0,
                "#636478"
                if key not in "ABZ"
                else {"A": "#0b6966", "B": "#8f2938", "Z": "#5d41a4"}[key],
                3,
            )
        outline(0, COLORS.get(key, SILVER))
        glyph(
            s,
            key,
            x,
            y,
            w,
            h,
            {"A": 30, "B": 23, "L": 21, "R": 21, "Z": 19}.get(key, 21),
        )
        s.end()

    for key in ("L", "R"):
        button(key)
    s.path(
        "M 18 140 C 20 52 87 22 146 33 C 202 42 249 54 300 54 C 351 54 398 42 454 33 C 513 22 580 52 582 140 C 592 228 589 360 561 397 C 542 424 495 411 484 373 L 463 305 C 322 333 330 240 345 222 C 358 190 242 190 255 222 C 270 240 278 333 137 305 L 116 373 C 105 411 58 424 39 397 C 11 360 8 228 18 140 Z",
        "#38385e",
    )
    s.path("M 36 171 C 16 319 41 438 98 389 L 133 265 Z", "#494975")
    s.path("M 564 171 C 584 319 559 438 502 389 L 467 265 Z", "#494975")
    s.path(
        "M 23 129 C 29 59 84 19 152 33 C 248 53 352 53 448 33 C 516 19 571 59 577 129 C 571 236 487 258 454 301 C 322 333 330 240 345 222 C 358 190 242 190 255 222 C 270 240 278 333 146 301 C 113 258 29 236 23 129 Z",
        "#6568a8",
    )
    s.path(
        "M 24 137 C 29 65 84 28 152 42 C 248 62 352 62 448 42 C 516 28 571 65 576 137 C 586 242 504 232 476 300 C 433 404 288 333 345 242 C 357 223 376 205 349 199 C 320 193 280 193 251 199 C 224 205 243 223 255 242 C 312 333 167 404 124 300 C 96 232 14 242 24 137 Z",
        "#52558b",
    )
    s.circle(118, 153, 96, "#5c6099")
    s.circle(484, 153, 96, "#5c6099")
    for x, y, r in ((118, 153, 72), (406, 280, 57)):
        s.circle(x, y, r + 5, "#686ba0")
        s.circle(x, y, r + 1, "#37385e")
        s.path(
            "M "
            + " L ".join(
                f"{x + dx * r / 100} {y + dy * r / 100}"
                for dx, dy in (
                    (0, -95),
                    (67, -67),
                    (95, 0),
                    (67, 67),
                    (0, 95),
                    (-67, 67),
                    (-95, 0),
                    (-67, -67),
                )
            )
            + " Z",
            "#20223a",
        )
    for r, color in (
        (53, "#b8b6b2"),
        (47, "#ece9e2"),
        (41, "#c2c0be"),
        (37, "#dddbd6"),
        (27, "#c2c0be"),
        (24, "#d9d7d3"),
    ):
        s.circle(118, 153, r, color)
    s.circle(406, 280, 47, "#e2a425")
    s.circle(406, 280, 41, "#ffcf38")
    s.circle(406, 282, 30, "#d49a1b")
    s.circle(406, 278, 27, "#ffcc29")
    s.label(406, 278, "C", 23, "#895509")
    s.circle(196, 280, 57, "#393a62")
    for d, color in ((5, "#1d203a"), (0, SILVER)):
        s.rect(181 - d, 234 - d, 30 + 2 * d, 92 + 2 * d, 6, color)
        s.rect(150 - d, 265 - d, 92 + 2 * d, 30 + 2 * d, 6, color)
    s.circle(196, 280, 9, "#b5b3b3")
    s.label(300, 121, "START", 15, WHITE)
    for key in "ZABXY" + DIRECTION:
        if key != pressed:
            button(key)
    if pressed != "Start":
        button("Start")
    if pressed:
        button(pressed)


class SVG:
    def __init__(self, layout=STRIX):
        self.layout = layout
        self.out = []

    def begin(self, key):
        self.out.append(
            f'<g class="key" data-key="{key}" tabindex="0" role="button" aria-label="{self.layout.labels[key]}">'
        )

    def end(self):
        self.out.append("</g>")

    def path(self, d, color):
        self.out.append(f'<path d="{d}" fill="{color}"/>')

    def circle(self, x, y, r, color):
        self.out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')

    def rect(self, x, y, w, h, r, color):
        self.out.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>'
        )

    def label(self, x, y, text, size, color):
        self.out.append(
            f'<text x="{x}" y="{y + size * 0.35:.1f}" font-size="{size}" fill="{color}" font-weight="800" text-anchor="middle">{escape(text)}</text>'
        )

    def arrow(self, key, x, y, r, color):
        points = " ".join(f"{px:.1f},{py:.1f}" for px, py in triangle(key, x, y, r))
        self.out.append(f'<polygon points="{points}" fill="{color}"/>')


def silhouettes(layout=STRIX):
    icons = {}
    for key in PRESS:
        surface = SVG(layout)
        cap(surface, key, 100, layout)
        icons[key] = (
            '<svg viewBox="-1 -1 102 102" aria-hidden="true">'
            + "".join(surface.out)
            + "</svg>"
        )
    return icons


def svg(layout=STRIX):
    surface = SVG(layout)
    art(surface, layout=layout)
    return (
        f'<svg viewBox="0 0 600 424" aria-label="{layout.title} button selector" xmlns="http://www.w3.org/2000/svg">'
        + "".join(surface.out)
        + "</svg>"
    )


class Paper:
    """ReportLab coordinates relative to the top left of the drawing."""

    def __init__(self, canvas):
        self.c = canvas

    def begin(self, key):
        pass

    def end(self):
        pass

    def path(self, d, color):
        path = self.c.beginPath()
        it = iter(d.split())
        for cmd in it:
            if cmd == "Z":
                path.close()
                continue
            op = {"M": path.moveTo, "L": path.lineTo, "C": path.curveTo}[cmd]
            op(
                *(
                    float(next(it)) * (-1 if i % 2 else 1)
                    for i in range(6 if cmd == "C" else 2)
                )
            )
        self.c.setFillColor(color)
        self.c.drawPath(path, stroke=0, fill=1)

    def circle(self, x, y, r, color):
        self.c.setFillColor(color)
        self.c.circle(x, -y, r, stroke=0, fill=1)

    def rect(self, x, y, w, h, r, color):
        self.c.setFillColor(color)
        self.c.roundRect(x, -y - h, w, h, r, stroke=0, fill=1)

    def label(self, x, y, text, size, color):
        self.c.setFillColor(color)
        self.c.setFont("DeckBold", size)
        self.c.drawCentredString(x, -y - size * 0.35, text)

    def arrow(self, key, x, y, r, color):
        points = triangle(key, x, y, r)
        path = self.c.beginPath()
        path.moveTo(points[0][0], -points[0][1])
        for px, py in points[1:]:
            path.lineTo(px, -py)
        path.close()
        self.c.setFillColor(color)
        self.c.drawPath(path, stroke=0, fill=1)
