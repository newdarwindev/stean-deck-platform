"""Physical legends for one logical selector. Button tokens remain stable on disk."""

from dataclasses import dataclass

SITE = "https://newdarwindev.github.io/stean-deck-platform/"
DIRECTIONS = {"↑": "Up", "→": "Right", "↓": "Down", "←": "Left"}


@dataclass(frozen=True)
class Edition:
    target: str
    controller: str
    title: str
    left: str
    right: str
    quick: str
    reset: str
    folder: str = ""

    @property
    def steam(self):
        return self.controller == "steam"

    @property
    def base(self):
        return SITE + self.folder

    @property
    def url(self):
        return self.base + "#fixture/"

    @property
    def labels(self):
        return {
            **DIRECTIONS,
            **{key: key for key in "ABXY"},
            "L": self.left,
            "R": self.right,
            "Z": self.quick,
            "Start": self.reset,
        }

    def public(self):
        return {
            "id": self.controller,
            "target": self.target,
            "title": self.title,
            "labels": self.labels,
            "url": self.base,
        }


STRIX = Edition("strix", "gamecube", "GameCube", "L", "R", "Z", "Start")
BAZZITE = Edition(
    "bazzite", "steam", "Steam Controller", "L1", "R1", "View", "Menu", "bazzite/"
)
EDITIONS = {e.target: e for e in (STRIX, BAZZITE)}


def edition(data):
    return EDITIONS[data["controller"]["target"]]
