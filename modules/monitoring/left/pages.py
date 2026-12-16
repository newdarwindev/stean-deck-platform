"""Small guest-local HTML pages sized for both split and single browser panes."""

from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop/viewer"))
from tones import ACCENT, BORDER


def host_css(css):
    return css.replace("@edge@", ACCENT["left"]).replace("@quiet@", BORDER["left"])


CSS = host_css("""
:root {color-scheme:dark; font:14px 'DejaVu Sans',sans-serif; color:#e2edff; background:#0c1522}
*{box-sizing:border-box}
body{max-width:1150px; margin:auto; padding:clamp(12px,3vw,28px)}
h1,h2,p {margin:0}
h1{font-size:clamp(19px,4vw,27px);letter-spacing:-.6px}
h2 {font-size:16px; color:#a4dcff; margin:22px 0 8px}
p{color:#abc0da;line-height:1.6;margin:6px 0}
header {border-bottom:1px solid #293f59;padding-bottom:12px;margin-bottom:14px}
header small{color:#6bdfbb; font-weight:bold; letter-spacing:1.6px; text-transform:uppercase}
header h1{margin-top:6px}
a{color:#7dd6ff;text-underline-offset:3px}
nav,.grid{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));margin:10px 0}
nav a,article {display:block;border-radius:9px;padding:13px 15px;border:1px solid @quiet@;background:#142438}
nav a{text-decoration:none;font-weight:bold}
nav a span {font-weight:normal; font-size:13px; display:block; margin-top:5px; color:#b4c9e1}
nav a:hover,nav a:focus-visible {border-color:@edge@;box-shadow:inset 0 0 0 1px @edge@;outline:none;background:#1b3752}
table{border-collapse:collapse;font-size:13px;width:100%;background:#111e30}
th,td{text-align:left;border-bottom:1px solid #263a53;padding:8px;overflow-wrap:anywhere}
th{background:#1a2c43;color:#c3d8ee}
pre{white-space:pre-wrap; overflow-wrap:anywhere; background:#111f33; border-radius:7px; margin:4px 0; padding:12px;font:13px/1.55 'DejaVu Sans Mono',monospace}
strong {color:#71deb6} .alert {color:#ffbe76}
iframe {width:100%;min-height:360px;height:80vh;background:#132034;border:1px solid #2e4761;border-radius:9px}
""")


def page(title, heading, tag, refresh=False):
    meta = '<meta http-equiv="refresh" content="30">' if refresh else ""
    return (
        f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"{meta}<title>{escape(title)}</title><style>{CSS}</style>"
        f"<header><small>{escape(tag)}</small><h1>{escape(heading)}</h1></header>"
    )


def home(links):
    body = page("Deck home", "Workstation", "Stean Deck   /   Left")
    return (
        body
        + "<nav>"
        + "".join(
            f'<a href="{escape(url, quote=True)}">{escape(title)} ↗'
            f"<span>{escape(description)}</span></a>"
            for title, description, url in links
        )
        + "</nav>"
    )
