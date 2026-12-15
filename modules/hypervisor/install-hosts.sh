#!/bin/sh
set -eu
cat >/etc/systemd/system/stean-hosts.service <<'UNIT'
[Unit]
Description=Restore Stean guest hostnames after cloud-init
After=cloud-init.service cloud-init-network.service
Before=k3s.service xrdp.service lightdm.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh /opt/stean/modules/hypervisor/update-hosts.sh

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable stean-hosts.service
systemctl restart stean-hosts.service
