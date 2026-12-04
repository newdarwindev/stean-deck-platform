#!/bin/bash
set -euo pipefail
cat > /etc/systemd/system/stean-health.service <<'UNIT'
[Unit]
Description=Sample private storage and OpenTelemetry health
After=k3s.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/stean/modules/monitoring/left/health.py
UMask=0077
UNIT
install -d -m 0755 /var/lib/stean-health
if [[ ! -s /var/lib/stean-health/qualification.sha256 ]]; then
    python3 -c 'import sys; sys.path.insert(0,"/opt/stean/modules/monitoring/left"); from health import object_digest; print(object_digest(write=True))' > /var/lib/stean-health/qualification.new
    mv /var/lib/stean-health/qualification.new /var/lib/stean-health/qualification.sha256
fi
cat > /etc/systemd/system/stean-health.timer <<'UNIT'
[Timer]
OnBootSec=30s
OnUnitInactiveSec=30s
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now stean-health.timer
systemctl start stean-health.service
