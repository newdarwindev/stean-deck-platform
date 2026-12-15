"""Scalable illustrations made from the fixture's example data. No live readings."""

from html import escape
from math import sin, cos, pi

INK = "#152645"
PAPER = "#f8f5eb"
NIGHT = "#0c192e"
ICE = "#e5f2ff"
SKY = "#67dcf3"
MINT = "#73e9ba"
GOLD = "#ffcb6b"
PINK = "#ff8ba5"
SLATE = "#9db6d0"
PALE = "#273f60"


class Canvas:
    def __init__(self, bg):
        self.parts = []
        self.box(0, 0, 960, 620, bg)

    def add(self, tag, **attrs):
        self.parts.append(
            "<"
            + tag
            + " "
            + " ".join(
                f'{key.replace("_", "-")}="{escape(str(value), quote=True)}"'
                for key, value in attrs.items()
            )
            + "/>"
        )

    def box(self, x, y, w, h, c, r=0, **opts):
        self.add("rect", x=x, y=y, width=w, height=h, fill=c, rx=r, **opts)

    def circle(self, x, y, r, c, **opts):
        self.add("circle", cx=x, cy=y, r=r, fill=c, **opts)

    def path(self, d, c, width=2, fill="none", **opts):
        self.add(
            "path",
            d=d,
            stroke=c,
            stroke_width=width,
            stroke_linejoin="round",
            stroke_linecap="round",
            fill=fill,
            **opts,
        )

    def line(self, x, y, x1, y1, c, width=2, **opts):
        self.path(f"M{x} {y}L{x1} {y1}", c, width, **opts)

    def text(self, x, y, s, c=INK, size=18, weight=400, anchor="start", face="Sans"):
        self.parts.append(
            f'<text x="{x}" y="{y}" fill="{c}" font-size="{size}" '
            f'font-family="DejaVu {face}" font-weight="{weight}" text-anchor="{anchor}">'
            f"{escape(str(s))}</text>"
        )

    def label(self, x, y, s, c=SLATE, size=16, anchor="start"):
        self.text(x, y, s, c, size, 700, anchor, "Sans Mono")

    def grid(self, x, y, w, h, step, c):
        for i in range(x, x + w + 1, step):
            self.line(i, y, i, y + h, c, 1)
        for j in range(y, y + h + 1, step):
            self.line(x, j, x + w, j, c, 1)

    def svg(self):
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="620" '
            'viewBox="0 0 960 620">' + "".join(self.parts) + "</svg>"
        )


def topology():
    s = Canvas(NIGHT)
    s.label(48, 55, "STEAN DECK    /    PRIVATE LINKS", SKY)
    s.text(48, 107, "One seat, four guests", ICE, 36, 700)
    s.box(50, 150, 860, 425, "#13243c", 22, stroke=PALE, stroke_width=2)
    s.label(75, 185, "STRIX   ·   KVM", SLATE)
    s.path("M480 268V300H267V333M480 300H693V333", SKY, 3)
    s.path("M267 420V461", GOLD, 3)
    s.path("M440 376H520", MINT, 3, stroke_dasharray="5 7")
    for x, y, title, sub, c in [
        (307, 181, "Ubuntu Viewer", "FreeRDP  +  SSH Workbench", SKY),
        (94, 333, "Left  ·  Kali", "Langfuse  /  Homarr  /  K3s", PINK),
        (520, 333, "Right  ·  Kali", "STRIX OBSERVE  /  K3s", MINT),
        (94, 461, "Nested Ubuntu", "Kiosk  /  Xfce", GOLD),
    ]:
        s.box(x, y, 346, 87, NIGHT, 12, stroke=c, stroke_width=2)
        s.text(x + 22, y + 35, title, c, 23, 700)
        s.text(x + 22, y + 65, sub, ICE, 17)
    for i, (c, t) in enumerate(
        (
            (SKY, "Two RDP sessions"),
            (MINT, "Private telemetry"),
            (GOLD, "Nested display"),
        )
    ):
        y = 462 + 34 * i
        s.line(535, y, 575, y, c, 4)
        s.text(590, y + 6, t, ICE, 17)
    return s


def trace():
    s = Canvas("#eff3fa")
    s.text(45, 67, "A single tool call", INK, 34, 700)
    s.label(912, 62, "ISOLATED INFERENCE", INK, 16, "end")
    cols = [123, 360, 594, 826]
    for x, t in zip(cols, ("Codex CLI", "Fixture", "Local tool", "Langfuse")):
        s.line(x, 136, x, 563, "#bbcde0", 2, stroke_dasharray="7 6")
        s.box(x - 94, 98, 188, 52, INK, 12)
        s.text(x, 131, t, ICE, 19, 700, "middle")
    for i, (a, b, t) in enumerate(
        (
            (0, 1, "Prompt"),
            (1, 0, "Arguments"),
            (0, 2, "Run command"),
            (2, 0, "Tool result"),
            (0, 1, "Follow-up"),
            (1, 0, "Final reply"),
            (0, 3, "Export the trace and usage via OpenTelemetry"),
        )
    ):
        c = ["#2659ab", "#862850", "#11775c"][i % 3]
        y = 209 + 57 * i
        x1, x2 = cols[a], cols[b]
        s.circle(x1, y, 6, c)
        s.line(x1, y, x2, y, c, 3)
        x3 = x2 + (-10 if b > a else 10)
        s.path(f"M{x3} {y - 7} L{x2} {y} L{x3} {y + 7}", c, 3)
        s.text((x1 + x2) / 2, y - 10, t, c, 17, 700, "middle")
    return s


def phases():
    s = Canvas("#102341")
    s.text(38, 50, "The lunar month", ICE, 29, 700)
    s.label(918, 46, "EARTH VIEW   ·   SCHEMATIC", GOLD, 16, "end")
    s.circle(480, 315, 207, "none", stroke="#395780", stroke_width=2)
    s.circle(480, 315, 90, "#183966")
    s.circle(480, 315, 62, "#246eab")
    s.path(
        "M434 289 Q456 260 485 271 L497 295 471 309 480 353 457 344Z M501 326 L531 307 526 339 504 361Z",
        MINT,
        1,
        MINT,
    )
    s.text(480, 433, "Earth", ICE, 16, 700, "middle")
    names = (
        "New",
        "Waxing crescent",
        "First quarter",
        "Waxing gibbous",
        "Full",
        "Waning gibbous",
        "Third quarter",
        "Waning crescent",
    )
    for i, name in enumerate(names):
        a = i * pi / 4
        x, y = 480 + 207 * cos(a), 315 - 207 * sin(a)
        s.circle(x, y, 35, "#08152a", stroke="#4f6790")
        # Project the fraction of the moon illuminated by the Sun.
        if i:
            points = []
            for k in range(41):
                angle = (k / 40 - 0.5) * pi
                sign = 1 if i <= 4 else -1
                points.append((x + sign * 34 * cos(angle), y + 34 * sin(angle)))
            for k in range(40, -1, -1):
                angle = (k / 40 - 0.5) * pi
                points.append(
                    (x + sign * 34 * cos(angle) * cos(a), y + 34 * sin(angle))
                )
            s.path(
                "M" + "L".join(f"{u:.2f} {v:.2f}" for u, v in points) + "Z",
                PAPER,
                1,
                PAPER,
            )
        s.text(x, y + 59, name, ICE, 16, 700, "middle")
    s.circle(927, 315, 57, GOLD)
    for j in range(-1, 2):
        y = 315 + j * 32
        s.path(f"M844 {y}h-63l9 -6m-9 6l9 6", GOLD, 2)
    s.label(814, 391, "SUN", GOLD, 15, "middle")
    return s


def rail():
    s = Canvas(PAPER)
    red, blue, green = "#c93f40", "#0f65a7", "#148767"
    s.text(48, 64, "Harbor transit", INK, 37, 700)
    s.label(909, 55, "WEEKDAYS    /    MAP 02", INK, 16, "end")
    s.path("M0 510Q210 432 355 480T660 436T985 352V620H0Z", "#c3e6ed", 1, "#c3e6ed")
    s.path("M70 315H340L492 163H897", red, 12)
    s.path("M70 436H307L493 250H890", blue, 12)
    s.path("M189 132V238L387 436H797", green, 12)
    stops = [
        (70, 315, "Depot", -22),
        (189, 132, "Hills", -22),
        (266, 315, "North Pier", -26),
        (340, 315, "Port", 32),
        (492, 163, "Museum", -22),
        (679, 163, "Eastbank", -22),
        (895, 163, "Park", -22),
        (70, 436, "Island", 39),
        (307, 436, "Docks", 39),
        (387, 436, "Slip", 39),
        (493, 250, "Union", 41),
        (688, 250, "Airport", 41),
        (890, 250, "Terminal", 41),
        (350, 393, "Bay", 11),
        (596, 436, "Sail loft", -24),
        (797, 436, "Reef", -24),
    ]
    for x, y, name, dy in stops:
        s.circle(x, y, 10, PAPER, stroke=INK, stroke_width=4)
        dx = {"North Pier": 43, "Port": 5, "Bay": 38, "Union": 24}.get(name, 0)
        s.text(x + dx, y + dy, name, INK, 17, 700, "middle")
    for idx, (name, c) in enumerate(
        (("North", red), ("Express", blue), ("Coast", green))
    ):
        x = 53 + 220 * idx
        s.line(x, 559, x + 41, 559, c, 9)
        s.text(x + 57, 565, name, INK, 19, 700)
    return s


def values():
    s = Canvas("#f2f5ec")
    colors = ["#d4e1d9", "#b7d7bd", "#78bd91", "#399f7c", "#127364", "#0f473f"]
    s.label(62, 68, "READING JOURNAL    ·    SAMPLE YEAR", colors[-1])
    s.text(62, 145, "A chapter a day", INK, 52, 700, face="Serif")
    for i, name in enumerate("J F M A M J J A S O N D".split()):
        s.text(122 + 65 * i, 212, name, INK, 17, 700)
    total = 0
    for day in range(7):
        s.text(
            60,
            246 + 27 * day,
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][day],
            INK,
            16,
        )
        for week in range(52):
            n = (week * 17 + day**3 + week * day + week // 11) % 6
            if 16 <= week < 21 or 41 <= week < 45:
                n = min(5, n + 2)
            total += n
            s.box(122 + 15 * week, 228 + 27 * day, 12, 23, colors[n], 3)
    s.text(62, 502, str(total), colors[-1], 42, 700)
    s.text(62, 535, "chapters read", INK, 18)
    s.text(600, 511, "Less", INK, 16)
    for i, c in enumerate(colors):
        s.box(656 + i * 30, 491, 24, 24, c, 4)
    s.text(850, 511, "More", INK, 16)
    return s


def spectrum():
    s = Canvas("#171c33")
    s.text(44, 67, "Building a tone", ICE, 34, 700)
    s.label(914, 62, "A4    /    440 Hz", GOLD, 18, "end")
    s.grid(200, 110, 720, 440, 20, "#29304d")
    for i, (label, c) in enumerate(
        (("440 Hz", SKY), ("880 Hz", MINT), ("1,320 Hz", PINK), ("Combined", GOLD))
    ):
        y = 169 + 108 * i
        s.label(42, y + 6, label, c, 19)
        s.line(200, y, 920, y, SLATE, 1)

        def wave(x):
            z = x * pi / 120
            values = [sin(z), sin(2 * z) / 2, sin(3 * z) / 3]
            return y - 33 * (values[i] if i < 3 else sum(values))

        s.path("M" + "L".join(f"{200 + x} {wave(x):.1f}" for x in range(721)), c, 3.5)
    s.path("M200 562v10h240v-10", SLATE)
    s.text(320, 598, "One cycle  ·  2.27 ms", ICE, 16, 400, "middle")
    return s


def mix():
    s = Canvas("#151628")
    s.label(45, 47, "STUDIO    /    SESSION 04", MINT)
    s.text(45, 99, "After hours", ICE, 36, 700)
    s.label(905, 78, "02:38     /     92 BPM", GOLD, 21, "end")
    s.box(44, 133, 870, 114, "#27283e", 14)
    for i in range(213):
        a = (1 + sin(i * 0.14) + 0.7 * abs(cos(i * 0.24))) * abs(16 * cos(i * 1.8))
        s.line(
            57 + 4 * i,
            190 - a,
            57 + 4 * i,
            190 + a,
            MINT if i < 130 else "#8186af",
            2.2,
        )
    s.line(577, 126, 577, 252, ICE, 3)
    for i, t in enumerate(
        ("Keys", "Strings", "Bass", "Kit", "Voice", "Room", "Master")
    ):
        x = 44 + 126 * i
        c = [GOLD, PINK, SKY, MINT, PINK, GOLD, ICE][i]
        s.box(x, 273, 114, 255, "#23253c", 14)
        s.text(x + 57, 312, t, c, 19, 700, "middle")
        s.line(x + 41, 338, x + 41, 498, NIGHT, 10)
        s.box(x + 22, 361 + 18 * ((i * 2 + 3) % 6), 38, 16, ICE, 4)
        for j in range(17):
            hue = MINT if j < 12 else GOLD if j < 15 else PINK
            s.box(
                x + 78,
                492 - 9 * j,
                13,
                6,
                hue if j < [12, 5, 10, 14, 9, 7, 15][i] else PALE,
                2,
            )
    s.path("M55 555L55 587L85 571Z", MINT, 2, MINT)
    s.label(109, 578, "PLAY    /    MIX 1", ICE, 17)
    s.text(914, 578, "STEREO     48 kHz", SLATE, 17, 700, "end")
    return s


def forecast():
    s = Canvas("#d9edf3")
    s.label(50, 53, "FAR CAPE    /    06:40", INK)
    s.text(47, 136, "Clear this morning", INK, 45, 700)
    s.text(44, 246, "18°", INK, 93, 700)
    s.text(250, 196, "Wind from the west", INK, 24, 700)
    s.text(250, 237, "9 knots    /    visibility 16 km", INK, 21)
    for i in range(12):
        a = i * pi / 6
        s.line(
            774 + 92 * cos(a),
            168 + 92 * sin(a),
            774 + 109 * cos(a),
            168 + 109 * sin(a),
            "#d58021",
            5,
        )
    s.circle(774, 168, 73, "#ffb53f")
    s.box(40, 291, 880, 291, "#f9fdff", 26)
    s.text(71, 342, "Tide height", INK, 23, 700)
    s.label(880, 341, "HIGH   09:15    /    2.4 m", INK, 17, "end")
    for y in range(371, 525, 50):
        s.line(81, y, 879, y, "#dde8ee", 1)
    wave = "M" + "L".join(
        f"{81 + i} {447 - 56 * sin((i - 150) * pi / 208):.1f}" for i in range(799)
    )
    s.path(wave + " L879 521H81Z", "none", 1, "#c7edef")
    s.path(wave, "#007793", 5)
    for i, t in enumerate(("00", "06", "12", "18", "24")):
        s.label(82 + i * 199, 554, t, INK, 16, "middle")
    s.circle(298, 391, 7, INK)
    return s


def orbit():
    s = Canvas(NIGHT)
    s.label(46, 54, "SURVEY    /    PASS TRACKER", SKY)
    s.text(45, 108, "Farside 03", ICE, 36, 700)
    s.circle(284, 347, 195, "#112a49", stroke=SKY, stroke_width=2)
    for i in (60, 132, 178):
        for rx, ry in [(195, i), (i, 195)]:
            s.add(
                "ellipse", cx=284, cy=347, rx=rx, ry=ry, stroke="#315577", fill="none"
            )
    s.line(89, 347, 479, 347, PALE)
    s.line(284, 152, 284, 542, PALE)
    s.add(
        "ellipse",
        cx=284,
        cy=347,
        rx=289,
        ry=74,
        fill="none",
        stroke=GOLD,
        stroke_width=3,
        transform="rotate(-36 284 347)",
    )
    s.circle(499, 178, 10, GOLD)
    s.circle(499, 178, 20, "none", stroke=GOLD, stroke_width=2)
    s.label(580, 163, "NEXT OVERPASS", MINT)
    s.text(578, 230, "03:16", ICE, 57, 700)
    s.text(580, 269, "UTC   ·   North station", SLATE, 21)
    for i, (key, value) in enumerate(
        (
            ("Altitude", "412 km"),
            ("Speed", "7.66 km/s"),
            ("Inclination", "51.6°"),
            ("Period", "92.8 min"),
        )
    ):
        y = 344 + 57 * i
        s.line(580, y - 32, 903, y - 32, PALE)
        s.text(580, y, key, SLATE, 18)
        s.text(903, y, value, ICE, 20, 700, "end")
    return s


def reading():
    s = Canvas("#f7f0dc")
    s.text(46, 94, "Field notes", INK, 56, 700, face="Serif")
    s.label(910, 84, "READING LIST    ·    03", INK, 19, "end")
    s.line(45, 127, 915, 127, INK, 3)
    for i, (title, sub, c, p) in enumerate(
        (
            ("Tide pools", "Natural history", "#bc503b", 72),
            ("Hidden trails", "Field guide", "#24676a", 41),
            ("An atlas of moss", "Botany", "#424677", 18),
        )
    ):
        x = 50 + i * 293
        s.box(x + 6, 173, 220, 264, "#c6bca8", 4)
        s.box(x, 167, 220, 264, c, 4)
        s.line(x + 14, 172, x + 14, 426, "#d5c6aa", 1)
        s.text(x + 35, 206, f"Vol. 0{i + 1}", PAPER, 22, 400, face="Serif")
        for n in range(11):
            s.add(
                "ellipse",
                cx=x + 116,
                cy=316,
                rx=70 - n * 3,
                ry=30,
                fill="none",
                stroke=PAPER,
                stroke_width=1.6,
                transform=f"rotate({n * 12 + i * 36} {x + 116} 316)",
            )
        s.text(x, 483, title, INK, 23, 700, face="Serif")
        s.text(x, 516, sub, INK, 17)
        s.box(x, 545, 172, 8, "#dbcfb4", 4)
        s.box(x, 545, 172 * p / 100, 8, c, 4)
        s.label(x + 184, 554, f"{p}%", INK)
    return s


def journey():
    s = Canvas("#284e50")
    s.label(49, 59, "COASTAL RAIL   /   BOOKING PASS", PAPER, 19)
    s.box(48, 106, 864, 458, PAPER, 25)
    for y in [106, 564]:
        s.circle(676, y, 20, "#284e50")
    s.line(676, 137, 676, 533, "#94a699", 2, stroke_dasharray="6 9")
    s.label(82, 170, "SUNDAY    08 MAY", INK)
    s.text(80, 245, "Westport", INK, 41, 700)
    s.text(636, 245, "Sand Bay", INK, 41, 700, "end")
    s.path("M319 230H402L387 215M402 230L387 245", "#c95232", 4)
    s.line(94, 336, 618, 336, INK, 4)
    for x in (94, 230, 363, 490, 618):
        s.circle(x, 336, 9, PAPER, stroke=INK, stroke_width=4)
    s.text(80, 394, "08:10", INK, 30, 700)
    s.text(636, 394, "09:47", INK, 30, 700, "end")
    s.text(354, 392, "1 h 37 min", INK, 19, 400, "middle")
    s.box(84, 442, 548, 67, "#e2e2cc", 11)
    s.label(106, 483, "DIRECT    /    PLATFORM  4", INK)
    for i, (name, value) in enumerate(
        (("TRAIN", "C17"), ("CAR", "03"), ("SEAT", "24A"))
    ):
        s.label(793, 179 + 125 * i, name, INK, 17, "middle")
        s.text(793, 240 + 125 * i, value, "#aa422a", 50, 700, "middle")
    return s


def patches():
    s = Canvas("#f5f6f5")
    s.text(42, 84, "Night garden", INK, 44, 700)
    s.label(912, 77, "PALETTE    /    06", INK, 19, "end")
    colors = ["#162439", "#364978", "#38665b", "#70b597", "#f1b67d", "#ecdde8"]
    for i, c in enumerate(colors):
        x = 43 + 148 * i
        s.box(x, 134, 134, 211, c, 16)
        s.label(x + 67, 386, c.upper(), INK, 18, "middle")
    s.box(43, 435, 430, 142, colors[0], 16)
    s.text(71, 529, "Aa", colors[5], 67, 700, face="Serif")
    s.text(199, 492, "Selected pair", colors[5], 22, 700)
    s.label(199, 533, "#162439 + #ECDDE8", colors[5])
    s.label(524, 462, "TINTS    /    FERN", INK)
    for i in range(10):
        rgb = [int(v + (255 - v) * i / 11) for v in (56, 102, 91)]
        s.box(523 + i * 39, 494, 39, 77, "#%02x%02x%02x" % tuple(rgb))
    return s


SCENES = {
    f.__name__: f
    for f in (
        topology,
        trace,
        phases,
        rail,
        values,
        spectrum,
        mix,
        forecast,
        orbit,
        reading,
        journey,
        patches,
    )
}


def draw(name):
    return SCENES[name]().svg()
