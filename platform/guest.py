#!/usr/bin/env python3
"""Run a command through the local management interface of one declared VM."""

import argparse
from pathlib import Path
import shlex
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/hypervisor"))
from guest import PROFILE, ssh

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("role", choices=sorted(PROFILE["roles"]))
    ap.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    if not args.command:
        ap.error("a guest command is required")
    ssh(PROFILE["roles"][args.role]["ssh"], shlex.join(args.command))
