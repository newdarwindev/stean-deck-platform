#!/bin/bash
set -euo pipefail
umask 077
unitdir="$HOME/.config/systemd/user"
mkdir -p "$unitdir"
base=$(cd "$(dirname "$0")"/../.. && pwd)
runtime=$(PYTHONPATH="$base/modules/hypervisor" python3 -c 'from guest import PROFILE; print(PROFILE.get("host", {}).get("runtime", "portable"))')
cat > "$unitdir/sdp-unlock.service" <<UNIT
[Unit]
Description=Unlock isolated viewer login keyring
After=sdp-viewer.service
[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=19
ExecCondition=/usr/bin/systemctl --user is-active --quiet sdp-viewer.service
ExecStart=/usr/bin/python3 "$base/modules/desktop/unlock.py"
UNIT
cat > "$unitdir/sdp-unlock.timer" <<'UNIT'
[Unit]
Description=Check isolated viewer session
[Timer]
OnBootSec=10s
OnUnitInactiveSec=10s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
if [[ $runtime == persistent ]]; then
    cat > "$unitdir/sdp-workspace.service" <<UNIT
[Unit]
Description=Stean Deck graphical workstation
After=sdp-viewer.service
StartLimitIntervalSec=0
[Service]
UMask=0077
ExecStart=/usr/bin/python3 "$base/modules/desktop/workspace.py"
Restart=on-failure
RestartSec=5
UNIT
    cat > "$unitdir/sdp-capacity.service" <<UNIT
[Unit]
Description=Publish measured Deck host capacity to the guest dashboard
After=sdp-right.service
StartLimitIntervalSec=0
[Service]
UMask=0077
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


if [[ $runtime == persistent ]]; then
    mkdir -p "$HOME/.config/autostart"
    sed -i 's@^Exec=.*@Exec=/usr/bin/systemctl --user start sdp-workspace.service@' "$appdir/stean-viewer.desktop"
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
