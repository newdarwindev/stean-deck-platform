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
mv -f "$credentials" "$config/langfuse.json"

codex=(sudo -Hu operator /usr/local/bin/codex)
"${codex[@]}" plugin marketplace add "$market"
"${codex[@]}" plugin add tracing@codex-observability-plugin
