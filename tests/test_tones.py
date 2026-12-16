"""The identity is subtle on dark surfaces and independent of status transitions."""

from pathlib import Path
import colorsys
import hashlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/desktop/viewer"))
from tones import ACCENT, FOCUS, SURFACE, TEXT, THEME, TINT, install, panel_theme
from header import heading


def channels(color):
    return bytes.fromhex(color[1:])


def luminance(value):
    def energy(c):
        v = c / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(
        weight * energy(component)
        for weight, component in zip((0.2126, 0.7152, 0.0722), channels(value))
    )


class Tones(unittest.TestCase):
    def test_chrome_matches_pinned_monitor_and_is_legible(self):
        for role in ("left", "right"):
            hue = (
                int.from_bytes(
                    hashlib.sha256(("guest/" + role).encode()).digest()[:4], "big"
                )
                / 2**32
            )
            self.assertEqual(
                channels(ACCENT[role]),
                bytes(round(v * 255) for v in colorsys.hsv_to_rgb(hue, 0.44, 0.90)),
            )
            for bg in (SURFACE[role], TINT[role]):
                for fg in (TEXT, ACCENT[role], FOCUS, "#ff8497", "#f7c76b", "#a6b8ca"):
                    self.assertGreater(
                        (0.05 + luminance(fg)) / (0.05 + luminance(bg)), 4.5
                    )
            for age in (None, 0, 18, 41):
                self.assertIn(ACCENT[role], heading(role, 81, None, age, 0))
            data = panel_theme(role)
            self.assertIn(ACCENT[role], data)
            self.assertIn(SURFACE[role], data)
            self.assertIn("gtk-contained-dark.css", data)
            self.assertNotIn("@ROLE@", data)
        self.assertNotEqual(SURFACE["left"], SURFACE["right"])
        self.assertLess(
            abs(luminance(SURFACE["left"]) - luminance(SURFACE["right"])), 0.01
        )

    def test_install_is_repeatable_and_preserves_user_owned_files(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            install(home, "right")
            path = home / ".themes" / THEME / "gtk-3.0/gtk-dark.css"
            stamp = path.stat().st_mtime_ns
            install(home, "right")
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            path.write_text("/* my desktop */")
            with self.assertRaises(ValueError):
                install(home, "left")
            self.assertEqual(path.read_text(), "/* my desktop */")
