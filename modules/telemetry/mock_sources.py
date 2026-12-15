"""Render reviewed, inert examples. Never execute text from a prompt."""

from functools import lru_cache
import json
from pathlib import Path

ROOT = Path(__file__).with_name("fixtures")
SHELL = "#!/usr/bin/env bash\nset -euo pipefail\nexport LC_ALL=C\n"


@lru_cache(maxsize=None)
def entries(family):
    return json.loads((ROOT / family / "index.json").read_text(encoding="utf-8"))


def source(family, name):
    record = entries(family)[name]
    if family == "sh":
        return "bash", f"bash {name}.sh", SHELL + record["body"] + "\n"
    raise ValueError("Unknown source family")


def render(family, name):
    title = entries(family)[name]["title"]
    language, instruction, body = source(family, name)
    return f"**{title}**\n\n{instruction}\n\n```{language}\n{body.rstrip()}\n```"
