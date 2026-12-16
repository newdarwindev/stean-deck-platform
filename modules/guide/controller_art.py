"""Original, labeled controller diagram shared by print and the web selector."""

from html import escape

DARK = "#101c32"
WHITE = "#f4f9ff"
COLORS = {
    "A": "#57e2ad",
    "B": "#ff8179",
    "X": "#c4d0e7",
    "Y": "#f6d46b",
    "Z": "#c9a4ff",
    "L": "#61d8fb",
    "R": "#ffce77",
    "Start": "#dae4f6",
}
DIRECTION = "↑→↓←"
NAMES = dict(zip(DIRECTION, ("Up", "Right", "Down", "Left")))


def triangle(key, x, y, r):
    i = DIRECTION.index(key)
    points = []
    for u, v in [(0, -1), (0.94, 0.72), (-0.94, 0.72)]:
        for _ in range(i):
            u, v = -v, u
        points.append((x + r * u, y + r * v))
    return points


def art(s):
    for key, x in (("L", 94), ("R", 420)):
        s.begin(key)
        s.rect(x, 0, 86, 41, 15, COLORS[key])
        s.label(x + 43, 15, key, 19, DARK)
        s.end()
    s.path(
        "M 75 65 C 95 25 141 19 193 42 C 243 58 357 58 407 42 C 459 19 505 25 525 65 C 562 117 584 222 582 258 C 580 293 547 304 523 280 L 453 212 C 433 190 419 247 382 234 C 352 224 338 196 300 196 C 262 196 248 224 218 234 C 181 247 167 190 147 212 L 77 280 C 53 304 20 293 18 258 C 16 222 38 117 75 65 Z",
        "#6373ac",
    )
    s.path(
        "M 69 120 C 65 55 118 26 178 49 C 235 74 365 74 422 49 C 482 26 535 55 531 120 C 527 174 479 206 435 181 C 398 161 378 187 350 171 C 323 151 277 151 250 171 C 222 187 202 161 165 181 C 121 206 73 174 69 120 Z",
        "#8392cd",
    )
    for x, y, r in [(136, 112, 58), (380, 184, 43), (219, 184, 53)]:
        s.circle(x, y, r, "#475689")
        s.circle(x, y, r - 5, "#263661")
    for r, color in [
        (41, "#a6b5ce"),
        (35, "#d3dcee"),
        (28, "#adbbd2"),
        (24, "#c3cfdf"),
    ]:
        s.circle(136, 112, r, color)
    s.circle(380, 184, 29, "#d79828")
    s.circle(380, 181, 23, "#ffce52")
    s.label(380, 181, "C", 19, "#895509")
    s.rect(62, 196, 41, 5, 2, "#94a5d9")
    s.rect(497, 196, 41, 5, 2, "#94a5d9")
    s.begin("Z")
    s.rect(444, 27, 73, 26, 11, COLORS["Z"])
    s.label(480, 40, "Z", 17, DARK)
    s.end()
    for key, x, y, r in (
        ("Y", 423, 84, 23),
        ("X", 517, 89, 23),
        ("A", 468, 120, 34),
        ("B", 422, 142, 21),
    ):
        s.begin(key)
        s.circle(x, y + 3, r + 3, "#33446d")
        s.circle(x, y, r, COLORS[key])
        s.label(x, y, key, 24 if key == "A" else 19, DARK)
        s.end()
    s.begin("Start")
    s.rect(263, 88, 74, 32, 16, "#263661")
    s.rect(265, 88, 70, 28, 14, COLORS["Start"])
    s.label(300, 102, "START", 13, DARK)
    s.end()
    for key, x, y in (
        ("↑", 219, 154),
        ("→", 249, 184),
        ("↓", 219, 214),
        ("←", 189, 184),
    ):
        s.begin(key)
        s.rect(x - 15, y - 15, 30, 30, 6, DARK)
        s.arrow(key, x, y, 9, "#9ce6ff")
        s.end()
    s.circle(219, 184, 12, "#41517c")


class SVG:
    def __init__(self):
        self.out = []

    def begin(self, key):
        self.out.append(
            f'<g class="key" data-key="{key}" tabindex="0" role="button" aria-label="{NAMES.get(key, key)}">'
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


def svg():
    surface = SVG()
    art(surface)
    return (
        '<svg viewBox="0 0 600 304" aria-label="GameCube button selector" xmlns="http://www.w3.org/2000/svg">'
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
