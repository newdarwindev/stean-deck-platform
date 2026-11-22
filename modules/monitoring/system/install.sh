#!/bin/bash
set -euo pipefail
base=/opt/stean/modules/monitoring/system
install_archive() {
    local name=$1 source=$2 dest=$3 writable=$4 filename=${5:-}
    install -d -m 0700 -o root -g root "$dest"
    cat > "/etc/systemd/system/$name.service" <<UNIT
[Unit]
Description=Retain bounded generations of local Kubernetes logs
After=k3s.service
[Service]
ExecStart=/usr/bin/python3 $base/archive.py --source $source --destination $dest $filename
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$writable
[Install]
WantedBy=multi-user.target
UNIT
}

case "$1" in
left)
    install -d -m 0750 -o root -g operator /var/lib/stean-health
    mkdir -p /var/lib/rancher/k3s/storage
    cat > /etc/systemd/system/stean-storage-watch.service <<UNIT
[Unit]
Description=Sample cluster storage capacity and persist threshold latches
After=k3s.service
[Service]
ExecStartPre=/usr/bin/python3 $base/storage.py --once
ExecStart=/usr/bin/python3 $base/storage.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/var/lib/stean-health /run/lock
[Install]
WantedBy=multi-user.target
UNIT
    cat > /etc/systemd/system/stean-smart.service <<UNIT
[Unit]
Description=Collect guest SMART health and temperature
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 $base/smart.py
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/var/lib/stean-health
UNIT
    cat > /etc/systemd/system/stean-smart.timer <<'UNIT'
[Unit]
Description=Sample guest disks each minute
[Timer]
OnBootSec=30s
OnUnitActiveSec=1min
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
    cat > /etc/systemd/system/stean-health-report.service <<UNIT
[Unit]
Description=Publish a filtered private report of cluster health
After=k3s.service stean-storage-watch.service stean-smart.service
[Service]
Type=oneshot
ExecStartPre=/usr/bin/install -d -m 0750 -o root -g operator /run/stean-health
ExecStart=/usr/bin/python3 $base/health.py
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/run
UNIT
    cat > /etc/systemd/system/stean-health-report.timer <<'UNIT'
[Unit]
Description=Refresh the private health report after each completed sample
[Timer]
OnBootSec=1min
OnUnitInactiveSec=2min
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
    systemctl daemon-reload
    systemctl enable --now stean-smart.timer stean-health-report.timer
    systemctl enable stean-storage-watch.service
    systemctl restart stean-storage-watch.service
    systemctl start stean-smart.service stean-health-report.service
    ;;
right)
    install_archive stean-log-archive /var/log/pods /var/log/stean-archive /var/log
    agent=/var/lib/rancher/k3s/agent
    install_archive stean-containerd-archive "$agent/containerd" "$agent/stean-log-archive" "$agent" "--filename containerd.log"
    systemctl daemon-reload
    systemctl enable stean-log-archive.service stean-containerd-archive.service
    systemctl restart stean-log-archive.service stean-containerd-archive.service
    ;;
*) exit 2 ;;
esac
