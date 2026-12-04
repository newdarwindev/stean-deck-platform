#!/bin/bash
set -euo pipefail
install -d -m 0755 /var/lib/stean-dashboard
cat > /etc/systemd/system/stean-fixture-api.service <<'UNIT'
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
systemctl daemon-reload
systemctl enable stean-fixture-api.service
systemctl restart stean-fixture-api.service
