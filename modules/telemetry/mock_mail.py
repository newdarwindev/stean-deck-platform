"""Read the guest's existing aerc account over verified IMAPS, without setting Seen."""

import configparser
import imaplib
import json
import os
import re
import ssl
import stat
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

PAGE = 10
MAX_BYTES = 128 * 1024
UID = re.compile(r"[1-9][0-9]{0,9}")


def valid_uid(value):
    return bool(UID.fullmatch(value)) and int(value) <= 0xFFFFFFFF


@contextmanager
def inbox(home=None):
    home = home or Path.home()
    identity = json.loads((home / "SOUL.accounts.json").read_bytes())
    address = identity["email"]
    user, _, host = address.partition("@")
    if (
        not re.fullmatch(r"[a-z0-9.-]+", user)
        or not re.fullmatch(r"[a-z0-9.-]+\.local", host)
        or host != identity["email_domain"]
    ):
        raise ValueError("Missing local mail identity")
    profile = home / ".config/aerc/fleet-mail.conf"
    info = profile.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Expected a private aerc profile")
    config = configparser.RawConfigParser()
    config.read(profile)
    url = urlsplit(config[user]["source"])
    if (
        url.scheme != "imaps"
        or url.hostname != host
        or url.port != 993
        or unquote(url.username or "") != address
        or not url.password
    ):
        raise ValueError("Unexpected IMAPS account")
    tls = ssl.create_default_context(cafile=str(home / ".config/fleet-lan/trust.pem"))
    with imaplib.IMAP4_SSL(host, 993, ssl_context=tls, timeout=6) as mail:
        if mail.login(address, unquote(url.password))[0] != "OK":
            raise ValueError("IMAP sign-in failed")
        status, data = mail.select("INBOX", readonly=True)
        if status != "OK":
            raise ValueError("Could not examine INBOX")
        yield mail, int(data[0]), host


def search(mail, *criteria):
    status, rows = mail.uid("SEARCH", None, *criteria)
    if status != "OK":
        raise ValueError("Search failed")
    ids = rows[0].decode("ascii").split()
    if not all(valid_uid(uid) for uid in ids):
        raise ValueError("Invalid UID")
    return sorted(ids, key=int, reverse=True)


def counts():
    with inbox() as (mail, total, _):
        return total, len(search(mail, "UNSEEN"))


def clean(value, limit=160):
    # Mail is text for a human. Strip terminal escapes, bidi controls and other
    # nonprinting input. Never render HTML, follow links or pass text to a shell.
    return "".join(c if c.isprintable() else " " for c in str(value)[:limit])


def fetch(mail, ids, *, header=False):
    """Fetch a page of headers or one message, preserving the requested UID order."""
    if not ids:
        return []
    if len(ids) > (PAGE if header else 1) or not all(valid_uid(uid) for uid in ids):
        raise ValueError("Invalid UID selection")
    section = "HEADER.FIELDS (FROM SUBJECT DATE)" if header else ""
    limit = 4096 if header else MAX_BYTES
    status, rows = mail.uid(
        "FETCH", ",".join(ids), f"(UID RFC822.SIZE BODY.PEEK[{section}]<0.{limit}>)"
    )
    if status != "OK":
        raise ValueError("Fetch failed")
    found = {}
    for row in rows:
        if not isinstance(row, tuple):
            continue
        meta, raw = row
        match = re.search(rb"\bUID ([0-9]+)\b", meta)
        size = re.search(rb"\bRFC822.SIZE ([0-9]+)\b", meta)
        if not match or not size or len(raw) > limit:
            raise ValueError("Invalid fetch response")
        uid = match[1].decode("ascii")
        if uid not in ids or uid in found:
            raise ValueError("Unexpected UID")
        found[uid] = render(uid, raw, int(size[1]), header)
    return [found[uid] for uid in ids if uid in found]


def render(uid, raw, size, header):
    oversized = size > MAX_BYTES
    msg = BytesParser(policy=policy.default).parsebytes(
        raw, headersonly=header or oversized
    )
    heading = f"UID {uid}   {clean(msg.get('Date', ''))}\nFrom  {clean(msg.get('From', ''))}\n      {clean(msg.get('Subject', '(no subject)'))}"
    if header:
        return heading
    if oversized:
        return (
            heading + "\n\nThis message exceeds 128 KiB. Open it in your mail client."
        )
    if len(raw) != size:
        raise ValueError("Incomplete message")
    part = msg.get_body(preferencelist=("plain",))
    if part is None or part.is_attachment():
        return heading + "\n\nNo plain text. Open this message in your mail client."
    body = part.get_content()
    return (
        heading
        + "\n\n"
        + "\n".join(clean(line, MAX_BYTES) for line in body.splitlines())
    )


def read(action):
    """Return a content-free receipt and text for the private terminal."""
    with inbox() as (mail, _, host):
        if action.startswith("read-"):
            ids = [action.removeprefix("read-")]
        elif action == "lifecycle":
            ids = search(mail, "HEADER", "List-ID", f'"<lifecycle.{host}>"')
        elif action in ("inbox", "latest", "unread"):
            ids = search(mail, "UNSEEN" if action == "unread" else "ALL")
        else:
            raise ValueError("Unknown mailbox action")
        listing = action in ("inbox", "unread")
        entries = fetch(mail, ids[: PAGE if listing else 1], header=listing)
        if not entries:
            return "empty", ""
        if listing:
            return (
                f"listed {len(entries)}",
                "Newest first. Use .mail read UID in Codex.\n\n" + "\n\n".join(entries),
            )
        return f"opened {ids[0]}", entries[0]
