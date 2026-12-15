"""Provision independent submission credentials for the two isolated devices."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import NamedTemporaryFile

STATE = Path("/var/lib/stean")
TOKEN_NAMES = {"left": "local collector", "right": "right collector"}


def digest(separate=False):
    dedicated = STATE / "usage-token-device"
    credential = dedicated if separate or dedicated.exists() else STATE / "usage-token"
    if not credential.exists():
        with credential.open("x") as stream:
            stream.write("tt_" + secrets.token_hex(30))
    return hashlib.sha256(credential.read_bytes()).hexdigest()


def enroll(digests):
    if (
        set(digests) != TOKEN_NAMES.keys()
        or not all(re.fullmatch("[0-9a-f]{64}", value) for value in digests.values())
        or len(set(digests.values())) != len(digests)
    ):
        raise ValueError("Expected a different submission credential for each device")

    statements = []
    for role, name in TOKEN_NAMES.items():
        statements.append(f"""
INSERT INTO api_tokens(user_id, token, name)
  SELECT id, '{digests[role]}', '{name}' FROM users WHERE username = 'stean-fixture'
  ON CONFLICT (user_id, name) DO UPDATE SET token = excluded.token;
""")
    sql = (
        """
BEGIN;
INSERT INTO users(github_id, username, display_name)
  VALUES (-1, 'stean-fixture', 'Isolated workspace') ON CONFLICT (username) DO NOTHING;
"""
        + "".join(statements)
        + "COMMIT;"
    )
    subprocess.run(
        [
            "kubectl",
            "-n",
            "stean",
            "exec",
            "-i",
            "sts/tokscale-postgres",
            "--",
            "psql",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "tokscale",
        ],
        input=sql.encode(),
        check=True,
    )

    value = subprocess.check_output(
        [
            "kubectl",
            "-n",
            "stean",
            "get",
            "secret",
            "tokscale-reader",
            "-o",
            "jsonpath={.data.password}",
        ]
    )
    directory = Path("/home/operator/.config/stean")
    owner = directory.stat()
    with NamedTemporaryFile(mode="w", dir=directory, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(base64.b64decode(value, validate=True).decode())
            os.fchown(stream.fileno(), owner.st_uid, owner.st_gid)
            stream.flush()
            temporary.replace(directory / "usage-reader")
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("digest", "separate", "enroll"))
    args = parser.parse_args()
    os.umask(0o077)
    STATE.mkdir(exist_ok=True, mode=0o700)
    if args.action in ("digest", "separate"):
        print(digest(args.action == "separate"))
    else:
        enroll(json.load(sys.stdin))


if __name__ == "__main__":
    main()
