#!/bin/bash
set -euo pipefail
cat > /etc/systemd/system/stean-claim-volume.service <<'UNIT'
[Unit]
Description=Activate thin-provisioned storage for the left Kubernetes node
After=local-fs.target
Before=k3s.service
[Service]
Type=oneshot
RemainAfterExit=yes
TimeoutStartSec=5min
ExecStart=/bin/bash /opt/stean/modules/monitoring/system/claim-volume.sh
[Install]
WantedBy=multi-user.target
UNIT
install -d /etc/systemd/system/k3s.service.d
cat > /etc/systemd/system/k3s.service.d/stean-claims.conf <<'UNIT'
[Unit]
Requires=stean-claim-volume.service
After=stean-claim-volume.service
UNIT
systemctl daemon-reload
systemctl enable stean-claim-volume.service
