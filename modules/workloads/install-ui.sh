#!/bin/bash
set -eu
unitdir="$HOME/.config/systemd/user"
mkdir -p "$unitdir"
base=$(cd "$(dirname "$0")"/../.. && pwd)
cat > "$unitdir/sdp-unlock.service" <<UNIT
[Unit]
Description=Unlock isolated viewer login keyring
After=sdp-viewer.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 "$base/modules/desktop/unlock.py"
UNIT
cat > "$unitdir/sdp-unlock.timer" <<'UNIT'
[Unit]
Description=Check isolated viewer session
[Timer]
OnBootSec=10s
OnUnitInactiveSec=10s
[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now sdp-unlock.timer
