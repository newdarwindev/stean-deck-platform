#!/bin/bash
set -euo pipefail
cat > /etc/systemd/system/stean-source-forward.service <<'UNIT'
[Unit]
After=k3s.service
[Service]
ExecStart=/usr/local/bin/kubectl -n stean-sources port-forward --address=127.0.0.1 deployment/source 17445:4318
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/stean-synthetic-turn.service <<'UNIT'
[Unit]
Description=Emit one synthetic local turn
After=stean-source-forward.service
[Service]
Type=oneshot
User=operator
ExecStart=/usr/bin/python3 /opt/stean/modules/telemetry/emit.py
UNIT
cat > /etc/systemd/system/stean-synthetic-turn.timer <<'UNIT'
[Timer]
OnBootSec=15s
OnUnitInactiveSec=2min
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now stean-source-forward stean-synthetic-turn.timer
kubectl -n stean-sources rollout status deployment/source --timeout=300s
for i in {1..15}; do
    if systemctl start stean-synthetic-turn; then exit 0; fi
    sleep 2
done
exit 1
