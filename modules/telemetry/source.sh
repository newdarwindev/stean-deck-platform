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
cat > /etc/systemd/system/stean-mock-llm.service <<'UNIT'
[Unit]
Description=Stean loopback Responses API test fixture
[Service]
User=operator
ExecStart=/usr/bin/python3 /opt/stean/modules/telemetry/mock_llm.py
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/stean-synthetic-turn.service <<'UNIT'
[Unit]
Description=Emit one synthetic local turn
After=stean-source-forward.service
[Service]
Type=oneshot
Restart=on-failure
RestartSec=20
UMask=0077
User=operator
ExecStart=/usr/bin/python3 /opt/stean/modules/telemetry/emit.py
UNIT
cat > /etc/systemd/system/stean-synthetic-turn.timer <<'UNIT'
[Timer]
OnBootSec=60s
OnUnitInactiveSec=2min
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl reset-failed stean-mock-llm stean-synthetic-turn 2>/dev/null || true
systemctl enable --now stean-source-forward stean-synthetic-turn.timer
systemctl enable stean-mock-llm
systemctl restart stean-mock-llm
install -m 0755 /dev/stdin /usr/local/bin/stean-mock-turn <<'COMMAND'
#!/bin/sh
exec /usr/bin/python3 /opt/stean/modules/telemetry/mock_turn.py "$@"
COMMAND
kubectl -n stean-sources rollout status deployment/source --timeout=300s
systemctl restart stean-source-forward
for i in {1..15}; do
    if systemctl start stean-synthetic-turn; then exit 0; fi
    sleep 2
done
exit 1
