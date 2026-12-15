#!/bin/bash
set -euo pipefail
test "$(hostname -s)" = right
test -e /opt/stean/.persistent-workstation
cat >/etc/systemd/system/stean-journal.service <<'UNIT'
[Unit]
Description=Publish event types from the guest system journal
[Service]
Type=oneshot
Group=operator
RuntimeDirectory=stean-journal
RuntimeDirectoryMode=0750
RuntimeDirectoryPreserve=yes
UMask=0027
ExecStart=/usr/bin/python3 /opt/stean/modules/monitoring/right/journal_view.py
ProtectSystem=strict
ProtectHome=true
NoNewPrivileges=yes
PrivateTmp=true
Nice=10
TimeoutStartSec=10s
UNIT
cat >/etc/systemd/system/stean-journal.timer <<'UNIT'
[Timer]
OnBootSec=30s
OnUnitInactiveSec=12s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now stean-journal.timer
