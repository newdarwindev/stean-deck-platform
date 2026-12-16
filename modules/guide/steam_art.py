"""Steam Controller front view and keycaps. Same drawing for SVG and paper."""

from editions import BAZZITE, DIRECTIONS

# 600 x 424. The dual square trackpads incline towards the centre. The upper
# shoulders are revealed here so they can be picked from the front view.
STEAM_KEYS = {
    "L": (85, 2, 108, 35),
    "R": (407, 2, 108, 35),
    "Z": (174, 49, 59, 30),
    "Start": (367, 49, 59, 30),
    "↑": (94, 55, 37, 39),
    "→": (131, 94, 39, 37),
    "↓": (94, 131, 37, 39),
    "←": (55, 94, 39, 37),
    "A": (467, 136, 42, 42),
    "B": (512, 91, 42, 42),
    "X": (422, 91, 42, 42),
    "Y": (467, 46, 42, 42),
}
ICE = "#72d3ff"
EMBER = "#ff9651"
PAPER = "#f5faff"
BLACK = "#070d13"
KEY = "#1c242e"
EDGE = "#526374"


def symbol(s, key, x, y, w, h, ink, bg):
    """Physical View (overlapping panels) and Menu (three strokes) symbols."""
    a, b = x + w / 2, y + h / 2
    if key == "Z":
        size = min(w * 0.53, h * 0.78)
        left = a - size * 0.54
        top = b - size * 0.45
        for dx, dy in ((0, 0), (0.34, 0.28)):
            u, v = left + size * dx, top + size * dy
            s.rect(u, v, size * 0.77, size * 0.62, size * 0.08, ink)
            s.rect(
                u + size * 0.10,
                v + size * 0.10,
                size * 0.57,
                size * 0.42,
                size * 0.025,
                bg,
            )
    elif key == "Start":
        d = min(w * 0.53, h * 0.81)
        for offset in (-0.27, 0, 0.27):
            s.rect(a - d / 2, b + offset * d - 0.055 * d, d, 0.11 * d, d * 0.045, ink)


def cap(s, key, size):
    # A white edge holds the black key when printed on both light and dark
    # backgrounds. View retains its actual legend at the smallest sizes.
    a = size / 2
    if key in "ABXY":
        s.circle(a, a, a, EDGE)
        s.circle(a, a, 0.445 * size, BLACK)
        s.label(a, a, key, size * 0.58, PAPER)
    elif key in DIRECTIONS:
        s.rect(0, 0, size, size, 0.14 * size, EDGE)
        s.rect(0.052 * size, 0.052 * size, 0.896 * size, 0.896 * size, 0.11 * size, KEY)
        s.arrow(key, a, a, 0.295 * size, PAPER)
    else:
        s.rect(0, 0.080 * size, size, 0.84 * size, 0.22 * size, EDGE)
        s.rect(0.05 * size, 0.13 * size, 0.90 * size, 0.74 * size, 0.17 * size, BLACK)
        if key in ("Z", "Start"):
            symbol(s, key, 0, 0.1 * size, size, 0.8 * size, ICE, BLACK)
        else:
            s.label(a, a, BAZZITE.labels[key], 0.49 * size, ICE)


def pad(s, mirror):
    # A small chamfer along each lower edge keeps the pads legible on paper.
    def contour(expand, color):
        def point(x, y):
            x += expand * (1 if x > 175 else -1)
            y += expand * (1 if y > 242 else -1)
            return f"{600 - x if mirror else x} {y}"

        p = point
        s.path(
            f"M {p(131, 172)} L {p(234, 190)} C {p(248, 193)} {p(254, 204)} {p(252, 216)} L {p(234, 312)} C {p(232, 324)} {p(224, 330)} {p(212, 328)} L {p(114, 310)} C {p(102, 308)} {p(95, 298)} {p(97, 284)} L {p(114, 187)} C {p(116, 177)} {p(121, 171)} {p(131, 172)} Z",
            color,
        )

    for size, color in ((5, "#383f47"), (3, BLACK), (0, "#4a525d"), (-2, "#252c34")):
        contour(size, color)
    for dx in (-8, 0, 8):
        s.circle((425 if mirror else 175) + dx, 250, 1.7, EDGE)


def stick(s, x):
    for r, fill in (
        (43, "#414c58"),
        (40, BLACK),
        (35, "#141b21"),
        (30, "#59616a"),
        (28, "#333b44"),
        (24, "#141920"),
        (22, "#242a33"),
    ):
        s.circle(x, 137, r, fill)
    s.circle(x, 135, 18, "#2c333b")


def art(s, pressed=None):
    def button(key):
        x, y, w, h = STEAM_KEYS[key]
        s.begin(key)
        active = key == pressed
        ink = BLACK if active else PAPER
        face = EMBER if active else KEY

        def outline(extra, color):
            if key in "ABXY":
                s.circle(x + w / 2, y + h / 2, w / 2 + extra, color)
            else:
                radius = 6 if key in DIRECTIONS else 12
                s.rect(
                    x - extra,
                    y - extra,
                    w + 2 * extra,
                    h + 2 * extra,
                    radius + extra,
                    color,
                )

        if active:
            outline(10, BLACK)
            outline(7, PAPER)
            outline(4, EMBER)
            outline(2, BLACK)
        elif key not in DIRECTIONS:
            outline(3, BLACK)
            outline(1, EDGE)
        outline(0, face)
        if key in DIRECTIONS:
            s.arrow(key, x + w / 2, y + h / 2, 11, ink)
        elif key in ("Z", "Start"):
            symbol(s, key, x, y, w, h, ink, face)
        else:
            s.label(
                x + w / 2,
                y + h / 2,
                key if key in "ABXY" else BAZZITE.labels[key],
                25 if key in "ABXY" else 20,
                ink,
            )
        s.end()

    s.path(
        "M 57 70 C 82 19 133 25 181 25 L 419 25 C 467 25 518 19 543 70 C 578 147 616 333 564 391 C 552 405 526 417 498 415 C 459 412 467 336 428 336 L 172 336 C 133 336 141 412 102 415 C 74 417 48 405 36 391 C -16 333 22 147 57 70 Z",
        "#526170",
    )
    s.path(
        "M 59 73 C 81 26 130 30 181 30 L 419 30 C 470 30 519 26 541 73 C 573 147 606 329 559 385 C 539 409 496 417 483 393 C 470 370 468 331 428 331 L 172 331 C 132 331 130 370 117 393 C 104 417 61 409 41 385 C -6 329 27 147 59 73 Z",
        "#131820",
    )
    s.path(
        "M 61 75 C 86 22 150 31 219 31 L 381 31 C 450 31 514 22 539 75 C 560 131 568 206 558 261 C 542 181 493 157 424 166 L 367 180 C 321 189 279 189 233 180 L 176 166 C 107 157 58 181 42 261 C 32 206 40 131 61 75 Z",
        "#303942",
    )
    s.path(
        "M 77 63 C 107 31 137 35 207 35 L 393 35 C 463 35 493 31 523 63 C 489 50 435 43 391 43 L 209 43 C 165 43 111 50 77 63 Z",
        "#435061",
    )
    s.rect(279, 32, 42, 4, 2, ICE)
    for x in (215, 385):
        stick(s, x)
    for mirror in (False, True):
        pad(s, mirror)
    s.circle(300, 105, 24, BLACK)
    s.circle(300, 105, 21, "#303741")
    s.circle(300, 105, 9, EDGE)
    s.circle(300, 105, 5, "#303741")
    s.circle(300, 64, 3, ICE)
    s.rect(270, 233, 60, 29, 13, BLACK)
    s.rect(273, 235, 54, 24, 11, "#28323d")
    for x in (289, 300, 311):
        s.circle(x, 247, 2.8, "#a5b5c5")
    for d, color in ((4, BLACK), (1, EDGE), (0, KEY)):
        s.rect(94 - d, 55 - d, 37 + 2 * d, 115 + 2 * d, 6, color)
        s.rect(55 - d, 94 - d, 115 + 2 * d, 37 + 2 * d, 6, color)
    s.circle(112.5, 112.5, 10, "#242c37")
    for key in STEAM_KEYS:
        if key != pressed:
            button(key)
    if pressed:
        button(pressed)
