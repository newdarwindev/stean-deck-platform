"""Small, typed command surface for the RIGHT operator's private guest desktop."""

import configparser
import fcntl
import imaplib
import os
import re
import subprocess
import sys
import termios
from pathlib import Path

import mock_display
import mock_mail
import mock_shutdown

HELP = {
    "mail": (
        "**RIGHT · Read mail**\n\n"
        "- `.mail status` shows total and unread counts.\n"
        "- `.mail inbox` or `.mail unread` lists up to ten messages with their UIDs.\n"
        "- `.mail read 42` opens UID 42. Substitute a UID from your list.\n"
        "- `.mail latest` or `.mail lifecycle` opens the newest matching message.\n\n"
        "Read on the guest desktop. Press q to close. Read flags stay unchanged. Large or HTML-only messages open as summaries."
    ),
    "shutdown": (
        "**RIGHT · Shut down this guest**\n\n"
        "- `.shutdown check` checks for busy jobs, shutdown blockers and permission.\n"
        "- `.shutdown request` opens a 45-second confirmation on the guest desktop. "
        "Press Enter to cancel. The system may require authentication.\n\n"
        "Save work and check for long tasks such as rendering before confirming."
    ),
}
HINT = "On RIGHT, enter `.mail list` or `.shutdown list` for help with mail or guest shutdown."
ACTIONS = {
    "mail-status",
    "mail-inbox",
    "mail-unread",
    "mail-latest",
    "mail-lifecycle",
    "shutdown-check",
    "shutdown-request",
}
STATES = {
    "busy": "Deferred. A renderer, heavy process or high load was detected.",
    "inhibited": "Deferred. A system shutdown blocker is active.",
    "denied": "The operating system does not allow power-off for this session.",
    "clear": "No automatic blocker found. Check for long jobs before requesting shutdown.",
    "auth": "No automatic blocker found. Power-off requires system authentication. Check for long jobs first.",
    "confirm": "Confirm on the RIGHT desktop within 45 seconds. Press Enter to cancel. No shutdown has been confirmed.",
    "pending": "A confirmation window is already open on RIGHT.",
}
ERROR = "Could not verify the guest response. Check the RIGHT desktop."
FAILURES = (
    OSError,
    ValueError,
    TypeError,
    AttributeError,
    LookupError,
    configparser.Error,
    subprocess.SubprocessError,
    imaplib.IMAP4.error,
    termios.error,
)


def valid(key):
    return key in ACTIONS or (
        key.startswith("mail-read-") and mock_mail.valid_uid(key[10:])
    )


def parse(prompt):
    family = re.match(r"\.(mail|shutdown)(?=[ \t]|$)", prompt, re.IGNORECASE | re.ASCII)
    if not family:
        return None
    name = family[1].lower()
    words = re.split(r"[ \t]+", prompt.lower())
    if len(words) == 2:
        action = "check" if words == [".shutdown", "status"] else words[1]
        key = name + "-" + action
        if key in ACTIONS:
            return {"id": key, "fleet": key}
    elif (
        len(words) == 3
        and words[:2] == [".mail", "read"]
        and mock_mail.valid_uid(words[2])
    ):
        key = "mail-read-" + words[2]
        return {"id": key, "fleet": key}
    return {"id": name + "-help", "reply": HELP[name]}


def result(key, output):
    """Validate the receipt without echoing arbitrary tool output into chat."""
    prefix = f"STEAN-FLEET {key} right "
    if not valid(key) or not output.startswith(prefix):
        return ERROR
    return _state_reply(key, output[len(prefix) :]) or ERROR


def _state_reply(key, state):
    """Return a reply only for a status allowed for this command."""
    if state == "unavailable":
        if key.startswith("mail-"):
            return "Inbox unavailable. Check the RIGHT account, desktop and mail connection."
        return "Shutdown check unavailable. No automatic power-off will run."
    if key == "mail-status":
        match = re.fullmatch(r"counts ([0-9]{1,10}) ([0-9]{1,10})", state)
        if match and int(match[2]) <= int(match[1]):
            return f"RIGHT inbox · {match[1]} total · {match[2]} unread. Use `.mail inbox` to browse."
    elif key.startswith("mail-"):
        if state == "empty":
            return "No matching message in the RIGHT inbox."
        if key in ("mail-inbox", "mail-unread"):
            if re.fullmatch(r"listed (?:[1-9]|10)", state):
                return "Opened the list on RIGHT. Press q to close, then use `.mail read UID`."
        elif (
            state.startswith("opened ")
            and mock_mail.valid_uid(state[7:])
            and (not key.startswith("mail-read-") or key[10:] == state[7:])
        ):
            return f"Opened UID {state[7:]} on RIGHT. Press q to close. Read flags are unchanged."
    elif state in STATES:
        if key == "shutdown-check" and state in ("confirm", "pending"):
            return None
        if key == "shutdown-request" and state in mock_shutdown.READY:
            return None
        return STATES[state]
    return None


def execute(key):
    if not valid(key):
        raise ValueError("Unknown guest command")
    if key.startswith("mail-"):
        mock_shutdown.guest()
    if key == "mail-status":
        total, unread = mock_mail.counts()
        return f"counts {total} {unread}"
    if key.startswith("shutdown-"):
        state = mock_shutdown.check()
        if key == "shutdown-check" or state not in mock_shutdown.READY:
            return state
    timeout = 15 if key == "shutdown-request" else 45
    return mock_display.desktop_request(key, Path(__file__).resolve(), timeout=timeout)


def console(key, ticket):
    """Only status tokens cross the desktop boundary. No message files or logs."""
    base = mock_display.runtime()
    base.mkdir(mode=0o700, exist_ok=True)
    notice = base / ticket

    def ack(state):
        if _state_reply(key, state) is None:
            state = "unavailable"
        tmp = notice.with_suffix(".tmp")
        tmp.write_text(state, encoding="ascii")
        tmp.replace(notice)

    try:
        if key == "shutdown-request":
            with (base / "power-confirm.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    ack("pending")
                    return
                mock_shutdown.confirm(ack)
        else:
            state, body = mock_mail.read(key.removeprefix("mail-"))
            if not body:
                ack(state)
                return
            with subprocess.Popen(
                ["/usr/bin/less", "-X", "-K", "-PRead only   q to close"],
                stdin=subprocess.PIPE,
                text=True,
                env={**os.environ, "LESSSECURE": "1", "LESSHISTFILE": "-"},
            ) as pager:
                ack(state)
                pager.communicate(body + "\n")
    except FAILURES:
        ack("unavailable")
        print("Could not complete the guest command.")


def main(args):
    os.umask(0o077)
    if len(args) == 1 and valid(args[0]):
        key = args[0]
        try:
            state = execute(key)
        except FAILURES:
            state = "unavailable"
        # Tool stdout is recorded before the provider can validate the receipt.
        if _state_reply(key, state) is None:
            state = "unavailable"
        print(f"STEAN-FLEET {key} right {state}")
        return
    if len(args) != 3:
        raise SystemExit("Expected a guest command")
    mode, key, ticket = args
    if (
        not valid(key)
        or key in ("mail-status", "shutdown-check")
        or not re.fullmatch("[0-9a-f]{32}", ticket)
    ):
        raise SystemExit("Invalid desktop request")
    mock_shutdown.guest()
    if mode == "--launch":
        title = (
            "Confirm guest shutdown"
            if key == "shutdown-request"
            else "Read-only guest mail"
        )
        return os.execv(
            "/usr/bin/xfce4-terminal",
            [
                "xfce4-terminal",
                "--disable-server",
                "--hide-menubar",
                "--hide-toolbar",
                "--dynamic-title-mode=none",
                "--title=" + title,
                "--geometry=78x22",
                "-x",
                "/usr/bin/python3",
                "-B",
                str(Path(__file__).resolve()),
                "--console",
                key,
                ticket,
            ],
        )
    if mode != "--console" or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Expected the local terminal")
    console(key, ticket)


if __name__ == "__main__":
    main(sys.argv[1:])
