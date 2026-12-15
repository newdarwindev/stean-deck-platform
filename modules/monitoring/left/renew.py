"""Renew the isolated native Langfuse browser sessions using their provisioned owner."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys

DIRECTORY = Path("/home/operator/.config/stean")


def usable(session, now):
    if not session.get("user") or not session.get("expires"):
        return False
    expires = datetime.fromisoformat(session["expires"].replace("Z", "+00:00"))
    return expires > now + timedelta(hours=12)


def current(path):
    if not path.is_file():
        return False
    result = subprocess.check_output(
        [
            "curl",
            "--silent",
            "--show-error",
            "--fail",
            "--max-time",
            "8",
            "--cookie",
            str(path),
            "https://localhost:8443/api/auth/session",
        ],
        timeout=12,
    )
    return usable(json.loads(result), datetime.now(timezone.utc))


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "workloads"))
    from diagnostics import secret, write_browser_profiles

    if all(
        current(DIRECTORY / (name + ".cookies")) for name in ("diagnostics", "sessions")
    ):
        return
    data = secret("otel-diagnostics")
    if not data.get("project-id"):
        raise ValueError("Diagnostics project is not provisioned")
    write_browser_profiles(secret("stean-project"), data["project-id"])


if __name__ == "__main__":
    main()
