#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/.."
target=${TARGET_HOST:-bazzite}
profile=${SDP_PROFILE:-profiles/bazzite.json}
if [[ ! $target =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]; then
    echo "Invalid Bazzite SSH alias" >&2
    exit 2
fi
if [[ ! $profile =~ ^profiles/[a-zA-Z0-9_-]+\.json$ ]]; then
    echo "Invalid Stean profile path" >&2
    exit 2
fi
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$target" \
    "cd .local/src/stean-deck-platform && PYTHONPATH=platform python3 - $profile" \
    < platform/launch_viewer.py
