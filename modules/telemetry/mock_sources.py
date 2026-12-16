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


def launcher(family, name, record):
    use = f"Save as `{name}.sh` and run `bash {name}.sh` in a guest terminal."
    if family == "ss":
        use += (
            " Pass 1, 2 or 3 to choose "
            + ", ".join(record["programs"])
            + ". Close the window to return."
        )
        packages = sorted({media_lock()["savers"][p] for p in record["programs"]})
        label = "XScreenSaver · " + ", ".join(packages)
    else:
        label = f"Debian main · {record['pkg']} · {record['license']}"
        if record.get("rom"):
            rom = media_lock()["roms"][record["rom"]]
            use += " Press Enter to start and use the arrow keys."
            if name == "falling":
                use += " X and Z are the NES buttons. Backspace is Select."
            elif name == "flooder":
                use += " Select a color with Up or Down and apply it with X."
            use += f" MIT homebrew from [{rom['repository']}](https://github.com/{rom['repository']}/tree/{rom['commit']}). The ROM and license are verified together."
    body = (
        SHELL
        + f"""# {label}
runner=/opt/stean/modules/telemetry/fixtures/arcade.py
"""
    )
    if family == "ss":
        body += 'choice=${1:-1}\ncase "$choice" in 1|2|3) ;; *) echo "Choose 1, 2 or 3" >&2; exit 2 ;; esac\n'
    body += "# On Stean, Strix fetches the selected packages over HTTPS for the isolated guest.\n"
    body += 'if test -r "$runner" && test -e /opt/stean/.persistent-workstation; then\n'
    body += f'  python3 "$runner" install {family} {name}\n'
    body += (
        f'  exec python3 "$runner" play {family} {name}'
        + (' "$choice"' if family == "ss" else "")
        + "\nfi\n"
    )
    body += (
        "# On a networked Debian desktop, use the signed distribution repositories.\n"
    )
    deps = packages if family == "ss" else [record["pkg"]]
    body += (
        "sudo apt-get update\nsudo apt-get install --no-install-recommends "
        + " ".join(deps)
        + (" ca-certificates curl" if record.get("rom") else "")
        + "\n"
    )
    if family == "ss":
        body += "case $choice in\n"
        for i, binary in enumerate(record["programs"], 1):
            body += f"  {i}) exec /usr/libexec/xscreensaver/{binary} -window -geometry 720x480 ;;\n"
        body += "esac\n"
    elif not record.get("rom"):
        body += f"exec /usr/games/{record['bin']}\n"
    else:
        base = f"https://raw.githubusercontent.com/{rom['repository']}/{rom['commit']}"
        file = Path(rom["path"]).name
        body += f"""tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
base={base}
curl -fsSL --proto '=https' "$base/{rom["path"]}" -o "$tmp/{file}"
curl -fsSL --proto '=https' "$base/LICENSE" -o "$tmp/LICENSE"
(
  cd "$tmp"
  printf '%s\\n' '{rom["sha256"]}  {file}' '{rom["licenseSHA256"]}  LICENSE' | sha256sum -c -
)
"""
        if name == "falling":
            from fixtures.arcade import NES_PAD

            body += (
                """# Give this launch an isolated keyboard profile.
export XDG_CONFIG_HOME="$tmp/config"
mkdir -p "$XDG_CONFIG_HOME/nestopia"
cat > "$XDG_CONFIG_HOME/nestopia/input.conf" <<'PAD'
"""
                + NES_PAD
                + "PAD\n"
            )
        arg = {"mgba": "-3 ", "mednafen": "-gb.xscale 3 -gb.yscale 3 "}.get(
            record["bin"], ""
        )
        body += f'/usr/games/{record["bin"]} {arg}"$tmp/{file}"\n'
    return "bash", use, body


@lru_cache(maxsize=1)
def media_lock():
    return json.loads((ROOT / "arcade-lock.json").read_text(encoding="utf-8"))


def one_page(name, item):
    from html import escape

    base = ROOT / "js"
    page = (base / "page.html.in").read_text(encoding="utf-8")
    parts = {
        "TITLE": escape(item["title"]),
        "RULES": escape(item["body"]),
        "NUMBER": f"{list(entries('js')).index(name) + 1:02}",
        "COLOR": item["tint"],
        "MODE": str(item["mode"]),
        "ENGINE": (base / (item["engine"] + ".js")).read_text(encoding="utf-8"),
    }
    page = page.replace("var(--fixture-accent)", item["tint"])
    for key, value in parts.items():
        marker = "/* @ENGINE@ */" if key == "ENGINE" else "@" + key + "@"
        page = page.replace(marker, value)
    return page


def emacs_game(name, item):
    # Each export has a private symbol prefix. Multiple different games can
    # coexist in a normal Emacs session without replacing each other's commands.
    base = ROOT / "elisp"

    def literal(value):
        if isinstance(value, list):
            return "(" + " ".join(map(literal, value)) + ")"
        return "nil" if value is None else json.dumps(value, ensure_ascii=False)

    page = (base / "game.el.in").read_text(encoding="utf-8")
    page = page.replace(
        "@ENGINE@",
        (base / (item["engine"] + ".el.in")).read_text(encoding="utf-8").strip(),
    )
    page = page.replace("sd-", "stean-" + name + "-")
    for key, value in {
        "NAME": name,
        "NUMBER": f"{list(entries('elisp')).index(name) + 1:02}",
        "MODE": str(item["mode"]),
        "RULES": item["body"],
        "DATA": literal(item.get("data")),
        "TITLE": item["title"],
    }.items():
        page = page.replace("@" + key + "@", value)
    return page


def source(family, name):
    record = entries(family)[name]
    if family == "viewer":
        cmd = (
            "python3 /opt/stean/modules/desktop/viewer/viewer_api.py install"
            if name == "install"
            else f"~/.local/bin/stean-viewer {name}"
        )
        prefix = (
            ""
            if name == "install"
            else "The Viewer enables commands at login. If needed, use `.viewer install`. "
        )
        return (
            "bash",
            prefix
            + "Paste into a local Ubuntu Viewer terminal. No command was sent to another machine.",
            cmd + "\n",
        )
    if family == "elisp":
        return "emacs-lisp", record["body"], emacs_game(name, record)
    if family == "js":
        return "html", record["body"], one_page(name, record)
    if family in ("ss", "game"):
        return launcher(family, name, record)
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


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 3 or sys.argv[1] not in {
        "viewer",
        "js",
        "elisp",
        "sh",
        "gh",
        "gha",
        "game",
        "ss",
    }:
        sys.exit("Pass a published family and name")
    family, name = sys.argv[1:]
    if name not in entries(family):
        sys.exit("Unknown fixture")
    sys.stdout.write(source(family, name)[2])
