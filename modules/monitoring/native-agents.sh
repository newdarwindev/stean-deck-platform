#!/bin/bash
set -euo pipefail
cd "$HOME"
if ! /usr/local/bin/codex agents --help >/dev/null 2>&1; then
    echo "The installed CLI has no Agents interface. Select Activity for observed sessions."
    exit 0
fi
if [[ -e /opt/stean/.persistent-workstation ]]; then
    exec /usr/local/bin/codex agents
fi
exec /usr/local/bin/codex --no-daemon agents --disable hooks \
    -c 'model="gpt-5.5"' -c 'model_provider="stean_fixture"' \
    -c 'model_providers.stean_fixture={name="Stean fixture",base_url="http://127.0.0.1:17601/v1",wire_api="responses",request_max_retries=0,stream_max_retries=0}' \
    -c 'sandbox_mode="read-only"' -c 'check_for_update_on_startup=false' \
    -c 'analytics.enabled=false' -c 'feedback.enabled=false'
