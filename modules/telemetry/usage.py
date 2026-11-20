"""Enroll one synthetic device in the isolated Tokscale service."""

import hashlib
import os
from pathlib import Path
import secrets
import subprocess

STATE = Path("/var/lib/stean")
credential = STATE / "usage-token"
os.umask(0o077)
if not credential.exists():
    with credential.open("x") as stream:
        stream.write("tt_" + secrets.token_hex(30))
digest = hashlib.sha256(credential.read_bytes()).hexdigest()
sql = f"""
BEGIN;
INSERT INTO users(github_id, username, display_name)
  VALUES (-1, 'stean-fixture', 'Isolated usage fixture') ON CONFLICT (username) DO NOTHING;
INSERT INTO api_tokens(user_id, token, name)
  SELECT id, '{digest}', 'local collector' FROM users WHERE username = 'stean-fixture'
  ON CONFLICT (user_id, name) DO UPDATE SET token = excluded.token;
COMMIT;
"""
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
