"""Initialize the lab board using Homarr's claimed onboarding session."""

from http.cookiejar import MozillaCookieJar
import json
import os
from pathlib import Path
import secrets
import urllib.error
import urllib.parse
import urllib.request

ORIGIN = "https://localhost:8444"
STATE = Path("/var/lib/stean/homarr")
STATE.mkdir(mode=0o700, exist_ok=True)
os.umask(0o077)
jar = MozillaCookieJar(str(STATE / "cookies"))
if (STATE / "cookies").exists():
    jar.load(ignore_discard=True, ignore_expires=True)
client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def api(path, payload=None, form=False):
    data = (
        None
        if payload is None
        else (
            urllib.parse.urlencode(payload).encode()
            if form
            else json.dumps(payload).encode()
        )
    )
    headers = {
        "Origin": ORIGIN,
        "X-Auth-Return-Redirect": "1",
        "Content-Type": "application/x-www-form-urlencoded"
        if form
        else "application/json",
    }
    with client.open(
        urllib.request.Request(ORIGIN + path, data=data, headers=headers), timeout=10
    ) as stream:
        result = stream.read()
    jar.save(ignore_discard=True)
    return json.loads(result) if result.strip().startswith((b"{", b"[")) else {}


def trpc(name, payload=None, query=False):
    arg = {"json": payload}
    path = "/api/trpc/" + name
    result = (
        api(path + "?" + urllib.parse.urlencode({"input": json.dumps(arg)}))
        if query
        else api(path, arg)
    )
    return result["result"]["data"]["json"]


def sign_in(password):
    csrf = api("/api/auth/csrf")["csrfToken"]
    api(
        "/api/auth/callback/credentials",
        {
            "csrfToken": csrf,
            "name": "operator",
            "password": password,
            "callbackUrl": ORIGIN,
        },
        form=True,
    )
    if not api("/api/auth/session").get("user"):
        raise RuntimeError("Homarr administrator sign-in failed")


def initialize():
    password = STATE / "owner-password"
    if not password.exists():
        password.write_text(secrets.token_urlsafe(30))
    creds = {
        "username": "operator",
        "password": password.read_text(),
        "confirmPassword": password.read_text(),
        "email": "operator@stean.invalid",
    }
    status = trpc("onboard.currentStep", query=True)
    if status["current"] != "finish":
        if status["current"] != "setup":
            api("/api/onboarding/claim", {})
        if status["current"] in ("start", "import"):
            trpc("onboard.nextStep")
        if trpc("onboard.currentStep", query=True)["current"] == "user":
            trpc("user.initUser", creds)
        if trpc("onboard.currentStep", query=True)["current"] == "setup":
            sign_in(password.read_text())
            api("/api/onboarding/claim", {})
            links = [
                (
                    "traces",
                    "Conversations",
                    "https://localhost:8443/project/conversations/traces",
                ),
                (
                    "sessions",
                    "Sessions",
                    "https://localhost:8443/project/conversations/sessions",
                ),
                ("usage", "Usage", "https://localhost:8445"),
            ]
            result = trpc(
                "onboard.completeSetup",
                dict(
                    server=dict(
                        defaultLocale="en",
                        defaultColorScheme="dark",
                        analyticsEnabled=False,
                    ),
                    board=dict(
                        name="Stean-status",
                        primaryColor="#53C6FF",
                        secondaryColor="#66DDCA",
                        itemRadius="md",
                        columnCount=12,
                    ),
                    apps=[
                        dict(
                            sourceId=k,
                            name=n,
                            href=url,
                            pingUrl=None,
                            iconUrl=None,
                            description=n,
                        )
                        for k, n, url in links
                    ],
                ),
            )
            (STATE / "board-id").write_text(result["boardId"])
    if not (STATE / "board-id").exists():
        raise RuntimeError(
            "Initialized board ID is missing from the installation record"
        )
    sign_in(password.read_text())
    trpc(
        "board.changeBoardVisibility",
        dict(id=(STATE / "board-id").read_text(), visibility="public"),
    )

    # The pinned Homarr schema represents each widget and its layout rows separately.
    # Add to the generated board in one transaction, preserving operator placements.
    import sqlite3
    import sys
    from uuid import NAMESPACE_URL, uuid5

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring/left"))
    from health import pvc_path

    board = (STATE / "board-id").read_text()
    widget = uuid5(NAMESPACE_URL, "stean/overview/" + board).hex[:24]
    with sqlite3.connect(
        (pvc_path("homarr-database") / "db.sqlite").as_uri() + "?mode=rw",
        uri=True,
        timeout=8,
    ) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        options = json.dumps(
            {
                "json": {
                    "embedUrl": ORIGIN + "/deck/overview.html",
                    "allowScrolling": True,
                }
            }
        )
        db.execute(
            "INSERT OR IGNORE INTO item(id,board_id,kind,options) VALUES(?,?,'iframe',?)",
            (widget, board, options),
        )
        for layout, width in db.execute(
            "SELECT id,column_count FROM layout WHERE board_id=?", (board,)
        ):
            section = db.execute(
                """SELECT il.section_id FROM item_layout il JOIN item i ON i.id=il.item_id
                                  WHERE il.layout_id=? AND i.board_id=? ORDER BY y_offset,x_offset LIMIT 1""",
                (layout, board),
            ).fetchone()
            if section:
                y = db.execute(
                    "SELECT coalesce(max(y_offset+height),0) FROM item_layout WHERE section_id=? AND layout_id=?",
                    (section[0], layout),
                ).fetchone()[0]
                db.execute(
                    "INSERT OR IGNORE INTO item_layout(item_id,section_id,layout_id,x_offset,y_offset,width,height) VALUES(?,?,?,0,?,?,5)",
                    (widget, section[0], layout, y, width),
                )


if __name__ == "__main__":
    initialize()
