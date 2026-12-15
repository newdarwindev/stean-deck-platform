"""Deterministic one-message replies for the isolated interactive Codex prompt."""

from pathlib import Path
import re

ROOT = Path(__file__).with_name("fixtures")
GREETINGS = (ROOT / "hi.txt").read_text(encoding="utf-8").splitlines()
HI = re.compile(r"(?:\.?hi[!.?]*|\[stean:hi\])", re.IGNORECASE | re.ASCII)


def direct_reply(prompts):
    """Count only earlier user prompts, so retries need no mutable session state."""
    if not prompts:
        return None
    prompt = prompts[-1].strip()
    if HI.fullmatch(prompt):
        cursor = sum(bool(HI.fullmatch(p.strip())) for p in prompts[:-1])
        i = cursor % len(GREETINGS)
        return {"id": f"hi-{i + 1}", "reply": GREETINGS[i]}
    return None
