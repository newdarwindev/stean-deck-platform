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
if [[ $(python3 "$base/modules/hypervisor/installation.py" --get SDP_STATE) == /srv/stean-deck/state ]]; then
    cat > "$unitdir/sdp-capacity.service" <<UNIT
[Unit]
Description=Publish measured Deck host capacity to the guest dashboard
After=sdp-right.service
[Service]
ExecStart=/usr/bin/python3 "$base/platform/capacity.py"
Restart=on-failure
RestartSec=10
[Install]
WantedBy=default.target
UNIT
    systemctl --user daemon-reload
    systemctl --user enable --now sdp-capacity.service
fi
systemctl --user daemon-reload
systemctl --user enable --now sdp-unlock.timer
appdir="$HOME/.local/share/applications"
mkdir -p "$appdir"
cat > "$appdir/stean-viewer.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Stean Deck Workstation
Exec=/usr/bin/python3 "$base/modules/desktop/workspace.py"
Icon=computer
Categories=System;RemoteAccess;
Terminal=false
DESKTOP
cat > "$appdir/stean-workbench.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Stean Deck SSH Workbench
Exec=/usr/bin/kitty --title "Stean SSH Workbench" python3 "$base/modules/desktop/workbench.py"
Icon=utilities-terminal
Categories=System;TerminalEmulator;
Terminal=false
DESKTOP


if [[ $(python3 "$base/modules/hypervisor/installation.py" --get SDP_STATE) == /srv/stean-deck/state ]]; then
    mkdir -p "$HOME/.config/autostart"
    cp "$appdir/stean-viewer.desktop" "$HOME/.config/autostart/stean-viewer.desktop"
    exit 0
fi
sed -i 's@/workspace.py@/console.py@' "$appdir/stean-viewer.desktop"

for role in left right; do
    cat > "$appdir/stean-$role-console.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Stean Deck ${role^} Console
Exec=/usr/bin/python3 "$base/modules/desktop/console.py" $role
Icon=computer
Categories=System;RemoteAccess;
Terminal=false
DESKTOP
done
