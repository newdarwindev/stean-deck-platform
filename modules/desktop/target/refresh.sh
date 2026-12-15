#!/bin/bash
# Dedicated retained targets. No changes to identity, credentials or the xrdp key.
set -euo pipefail
test "$(hostname -s)" = "$1"
test -e /opt/stean/.persistent-workstation
case "$1" in
    left|right) ;;
    kiosk) exit 0 ;;
    *) exit 2 ;;
esac
loginctl enable-linger operator
uid=$(id -u operator)
systemctl start "user@$uid.service"
as_operator() {
    sudo -Hu operator env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"
}
install -d -m 0755 /etc/systemd/user
cat > /etc/systemd/user/stean-shell.service <<'UNIT'
[Unit]
Description=Stean persistent remote shell
ConditionUser=operator
StartLimitIntervalSec=0
[Service]
UMask=0077
ExecStart=/usr/bin/tmux -u -L stean-shell -f /opt/stean/modules/desktop/target/shell.conf -D
Restart=always
RestartSec=3
[Install]
WantedBy=default.target
UNIT
as_operator systemctl --user daemon-reload
as_operator systemctl --user enable --now stean-shell.service
