#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")/.."
target=${TARGET_HOST:-bazzite}
if [[ ! $target =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]; then
    echo "Invalid Bazzite SSH alias" >&2
    exit 2
fi

tar -cf - tests/mock_check.py tests/guest_telemetry.py modules/telemetry/mock_turn.py |
    ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$target" '
        set -eu
        work=$(mktemp -d)
        trap '\''rm -rf -- "$work"'\'' EXIT
        tar -xf - -C "$work"
        python3 "$work/tests/mock_check.py" --checkout "$HOME/.local/src/stean-deck-platform"
    '
