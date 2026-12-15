"""Render reviewed, inert examples. Never execute text from a prompt."""

from functools import lru_cache
import json
from pathlib import Path

ROOT = Path(__file__).with_name("fixtures")
SHELL = "#!/usr/bin/env bash\nset -euo pipefail\nexport LC_ALL=C\n"


@lru_cache(maxsize=None)
def entries(family):
    return json.loads((ROOT / family / "index.json").read_text(encoding="utf-8"))


def workflow(record):
    from textwrap import indent

    template = (ROOT / "gha/workflow.yaml.in").read_text(encoding="utf-8")
    matrix = """    strategy:
      fail-fast: false
      matrix:
        python: ['3.11', '3.12', '3.13', '3.14']
"""
    artifact = """      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: source-digest
          path: source.sha256
          if-no-files-found: error
          retention-days: 7"""
    for key, value in {
        "TITLE": json.dumps(record["title"]),
        "RUNNER": record.get("runner", "ubuntu-latest"),
        "MATRIX": matrix if record.get("matrix") else "",
        "DEPTH": "0" if record.get("full") else "1",
        "PYTHON": "${{ matrix.python }}" if record.get("matrix") else "3.13",
        "ARTIFACT": artifact if record.get("artifact") else "",
        "BODY": indent(record["body"], "          "),
    }.items():
        template = template.replace(f"@{key}@", value)
    return template.rstrip() + "\n"


def source(family, name):
    record = entries(family)[name]
    if family == "sh":
        return (
            "bash",
            f"Save as {name}.sh and run `bash {name}.sh`.",
            SHELL + 'cd "$HOME"\n' + record["body"] + "\n",
        )
    if family == "gha":
        return (
            "yaml",
            f"Manual workflow for this repository. Review before saving as `.github/workflows/{name}.yml`.",
            workflow(record),
        )
    if family == "gh":
        guard = """repo=${1:?Pass OWNER/REPO}
[[ $repo =~ ^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$ && ${repo#*/} != .. && ${repo#*/} != . ]] || exit 2
"""
        return (
            "bash",
            f"With GitHub CLI signed in, run `bash {name}.sh OWNER/REPO`.",
            SHELL + guard + record["body"] + "\n",
        )
    raise ValueError("Unknown source family")


def render(family, name):
    title = entries(family)[name]["title"]
    language, instruction, body = source(family, name)
    return f"**{title}**\n\n{instruction}\n\n```{language}\n{body.rstrip()}\n```"
