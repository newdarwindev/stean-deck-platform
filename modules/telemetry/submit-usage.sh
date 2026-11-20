#!/bin/bash
set -euo pipefail
export TOKSCALE_API_TOKEN
TOKSCALE_API_TOKEN=$(cat "$CREDENTIALS_DIRECTORY/usage-token")
exec /usr/local/bin/tokscale submit --client codex --timeout 3
