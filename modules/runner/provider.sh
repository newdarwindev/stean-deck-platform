#!/bin/bash
set -euo pipefail
install -d -m 0755 /var/lib/stean-dashboard
unit=/etc/systemd/system/stean-fixture-api.service
staged=$(mktemp)
trap 'rm -f "$staged"' EXIT
cat > "$staged" <<'UNIT'
[Unit]
Description=Read-only loopback repository fixture API
After=sdp-slot@0.service sdp-slot@2.service
[Service]
Type=simple
ExecStartPre=+/usr/bin/python3 /opt/stean/modules/runner/provider.py seed
DynamicUser=true
ExecStart=/usr/bin/python3 /opt/stean/modules/runner/provider.py
ProtectSystem=strict
ReadWritePaths=/var/lib/stean-dashboard
NoNewPrivileges=true
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
if [[ -e "$unit" ]]; then
    cmp -s "$staged" "$unit" || {
        echo "Unexpected existing unit at $unit; preserving it" >&2
        exit 1
    }
else
    install -m 0644 "$staged" "$unit"
    systemctl daemon-reload
fi
systemctl enable stean-fixture-api.service
if ! systemctl is-active --quiet stean-fixture-api.service; then
    systemctl start stean-fixture-api.service
fi
