#!/bin/bash
set -euo pipefail
test "$(hostname -s)" = left
test -e /opt/stean/.persistent-workstation
test -s /var/lib/stean-health/cluster.uid
install -d -m 2750 -o root -g operator /var/lib/stean-graphs
cat >/etc/systemd/system/stean-graphs.service <<'UNIT'
[Unit]
Description=Bounded Langfuse host and thread measurements for the Stean viewer
After=k3s.service
[Service]
UMask=0077
ExecStart=/usr/bin/python3 /opt/stean/modules/monitoring/left/graph_source.py
Restart=on-failure
RestartSec=15
Environment=HOME=/tmp
ProtectSystem=strict
ReadWritePaths=/var/lib/stean-graphs
ProtectHome=true
PrivateTmp=true
NoNewPrivileges=true
Nice=8
MemoryMax=192M
[Install]
WantedBy=multi-user.target
UNIT

cat >>/etc/systemd/user/stean-ui.service <<'UNIT'
[Unit]
Wants=stean-langfuse.service
UNIT
cat >/etc/systemd/user/stean-langfuse.service <<'UNIT'
[Unit]
Description=Packaged Langfuse Monitor for the dedicated Xfce session
ConditionUser=operator
PartOf=stean-ui.service
After=stean-ui.service
StartLimitIntervalSec=120
StartLimitBurst=10
[Service]
UMask=0077
EnvironmentFile=%t/stean-ui.env
Environment=TZ=UTC
ExecCondition=/usr/bin/test ! -f %h/.cache/conky/monitor-memory-blocked
ExecCondition=/bin/sh -c '/usr/bin/xset q >/dev/null'
ExecStart=/usr/bin/python3 /opt/stean/modules/monitoring/left/observations.py
ExecStopPost=/usr/bin/python3 /opt/stean/modules/monitoring/left/memory_guard.py
MemoryHigh=380M
MemoryMax=476M
MemorySwapMax=0
RuntimeMaxSec=4h
OOMPolicy=stop
Restart=always
RestartSec=6
TimeoutStopSec=8
UNIT
systemctl daemon-reload
systemctl enable --now stean-graphs.service
stamp=/var/lib/stean-graphs/version
version=$(sha256sum /opt/stean/{modules/monitoring/left/{graph_source.py,install-graphs.sh},packaged/langfuse-monitor/{host_activity,trace_activity}.py} | sha256sum | cut -d' ' -f1)
if [[ -s $stamp && $(cat "$stamp") != "$version" ]]; then
    systemctl restart stean-graphs.service
fi
printf '%s\n' "$version" > "$stamp"
