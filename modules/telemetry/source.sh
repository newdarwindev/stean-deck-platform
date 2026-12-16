#!/bin/bash
set -euo pipefail
# Retire only the old two-minute emitter. Preserve its logs and history.
if systemctl cat stean-synthetic-turn.timer >/dev/null 2>&1; then
    systemctl disable --now stean-synthetic-turn.timer
fi
if systemctl cat stean-synthetic-turn.service >/dev/null 2>&1; then
    systemctl stop stean-synthetic-turn.service
fi
if [[ ${1:-} == --retire-timer ]]; then exit 0; fi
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
systemctl daemon-reload
systemctl reset-failed stean-mock-llm 2>/dev/null || true
systemctl enable --now stean-source-forward
systemctl enable stean-mock-llm
systemctl restart stean-mock-llm
install -m 0755 /dev/stdin /usr/local/bin/stean-mock-turn <<'COMMAND'
#!/bin/sh
exec /usr/bin/python3 /opt/stean/modules/telemetry/mock_turn.py "$@"
COMMAND
kubectl -n stean-sources rollout status deployment/source --timeout=300s
systemctl restart stean-source-forward
curl --retry 12 --retry-connrefused --retry-delay 1 --max-time 4 -fsS http://127.0.0.1:17601/healthz >/dev/null
