#!/bin/bash
set -euo pipefail
market=/opt/stean/langfuse-marketplace
config=/home/operator/.codex
install -d -m 0755 "$market/.agents/plugins"
install -m 0644 /opt/stean/modules/telemetry/langfuse-marketplace.json "$market/.agents/plugins/marketplace.json"
install -d -m 0700 -o operator -g operator "$config"
credentials=$(mktemp "$config/.langfuse.XXXXXXXX")
trap 'rm -f "$credentials"' EXIT
cat > "$credentials"
chown operator:operator "$credentials"
if [[ -e "$config/langfuse.json" ]] && ! cmp -s "$credentials" "$config/langfuse.json"; then
    echo "Existing operator tracing configuration differs. Refusing to replace it." >&2
    exit 1
fi
if [[ ! -e "$config/langfuse.json" ]]; then
    mv "$credentials" "$config/langfuse.json"
fi

codex=(sudo -Hu operator /usr/local/bin/codex)
if "${codex[@]}" plugin list --json | python3 -c '
import json,sys
for item in json.load(sys.stdin)["installed"]:
    if item["pluginId"] == "tracing@codex-observability-plugin":
        ok = (item["installed"] and item["enabled"] and item["version"] == "0.4.3"
              and item["source"]["path"] == "/opt/stean/langfuse-marketplace/plugins/tracing")
        sys.exit(0 if ok else 2)
sys.exit(1)'; then
    exit 0
elif [[ $? -ne 1 ]]; then
    echo "Unexpected tracing plugin configuration. Check the operator marketplace." >&2
    exit 1
fi
"${codex[@]}" plugin marketplace add "$market"
"${codex[@]}" plugin add tracing@codex-observability-plugin
