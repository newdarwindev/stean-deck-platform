#!/bin/bash
set -euo pipefail
case "$1" in
    left) origin=https://localhost:8445 ;;
    right) origin=https://left:8445 ;;
    *) exit 2 ;;
esac
credential=/var/lib/stean/usage-token
if [[ -s $credential-device ]]; then credential=$credential-device; fi
test -s "$credential"
cat > /etc/systemd/system/stean-usage.service <<UNIT
[Unit]
Description=Submit this device's synthetic local token usage to the private hub
After=network-online.target stean-tokscale-gateway.service
[Service]
Type=oneshot
Restart=on-failure
RestartSec=45
UMask=0077
User=operator
WorkingDirectory=/home/operator
LoadCredential=usage-token:$credential
Environment=XDG_CONFIG_HOME=/home/operator/.config/stean/usage
Environment=TOKSCALE_API_URL=$origin
Environment="TOKSCALE_DEVICE_NAME=Stean $1"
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
curl -fsS --retry 10 --retry-delay 1 --retry-all-errors --max-time 5 "$origin/healthz" >/dev/null
systemctl start stean-usage
