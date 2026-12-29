"""Guard the contrast of Folio's semantic text and surface tokens."""
from pathlib import Path
import re
import unittest

STYLE = (Path(__file__).parents[1] / "app/index.html").read_text(encoding="utf-8").split("</style>")[0]


def luminance(rgb):
    def linear(channel):
        c = channel / 255
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    return sum(weight * linear(c) for weight, c in zip((.2126, .7152, .0722), rgb))


class ThemeContrast(unittest.TestCase):
    def test_normal_text(self):
        for theme in (":root", "body.light"):
            block = STYLE.split(theme + "{", 1)[1].split("}", 1)[0]
            colors = {key: bytes.fromhex(value if len(value) == 6 else "".join(c*2 for c in value)) for key, value in
                      re.findall(r"--([a-z-]+):#([0-9a-f]{3}(?:[0-9a-f]{3})?)\b", block)}
            for surfaces, roles in (
                ("bar side box bg pop surface over field unread", "ink text muted dim a"),
                ("box bg over", "read"),
                ("selection", "selected-ink selected-detail"),
                ("action action-hover", "on-action"),
                ("pop bg", "positive negative"),
            ):
                for surface in surfaces.split():
                    for role in roles.split():
                        with self.subTest(theme=theme, surface=surface, role=role):
                            low, high = sorted(luminance(colors[k]) for k in (surface, role))
                            self.assertGreaterEqual((high + .05) / (low + .05), 4.5)
