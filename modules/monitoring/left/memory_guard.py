"""Keep automatic launch disabled after an over-limit monitor, including a cgroup OOM."""

import os
from pathlib import Path

LIMIT_MB = 500
WARN_MB = 120
MARKER = Path.home() / ".cache/conky/monitor-memory-blocked"


def warning(rss):
    return f"🟨⚠️💾 MEMORY WARNING: {rss:.1f} MB RSS 💾⚠️🟨"


def block(reason, marker=MARKER):
    marker.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    marker.write_text(reason + "\n")


def permitted(rss, marker=MARKER):
    if rss >= LIMIT_MB:
        block(warning(rss), marker)
        return False
    return True


if __name__ == "__main__" and os.environ.get("SERVICE_RESULT") == "oom-kill":
    block("The monitor exceeded its memory cgroup. Automatic launch disabled.")
