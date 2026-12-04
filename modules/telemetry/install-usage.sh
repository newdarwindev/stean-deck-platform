#!/bin/bash
set -euo pipefail
if [[ $(hostname -s) == left ]]; then
    python3 /opt/stean/modules/telemetry/usage.py
fi
cat > /etc/systemd/system/stean-usage.service <<'UNIT'
[Unit]
Description=Submit synthetic local token usage to the private hub
After=stean-tokscale-gateway.service
[Service]
Type=oneshot
User=operator
WorkingDirectory=/home/operator
LoadCredential=usage-token:/var/lib/stean/usage-token
Environment=XDG_CONFIG_HOME=/home/operator/.config/stean/usage
Environment=TOKSCALE_API_URL=https://left:8445
Environment=SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
ExecStartPre=/usr/bin/python3 /opt/stean/modules/telemetry/fixture-prices.py
ExecStart=/bin/bash /opt/stean/modules/telemetry/submit-usage.sh
TimeoutStartSec=120
UNIT
cat > /etc/systemd/system/stean-usage.timer <<'UNIT'
[Timer]
OnBootSec=2min
OnUnitInactiveSec=5min
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now stean-usage.timer
systemctl start stean-usage
