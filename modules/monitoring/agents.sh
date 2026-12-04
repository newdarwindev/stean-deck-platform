#!/bin/sh
if command -v codex >/dev/null 2>&1 && codex agents --help >/dev/null 2>&1; then
    exec codex agents
fi
echo "Local agent interface unavailable"
exec python3 /opt/stean/modules/monitoring/sessions.py
