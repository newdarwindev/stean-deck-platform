#!/bin/bash
# Converge only the managed viewer. Keep the enrolled keyring, trust and SSH files.
set -euo pipefail
test "$1" = viewer
test "$(hostname -s)" = viewer
test -e /opt/stean/.persistent-workstation
src=/opt/stean/modules/desktop/viewer
home=/home/deck
uid=$(id -u deck)
install -d -o deck -g deck -m 0700 "$home/.local/bin"
bash "$src/link-launchers.sh"
as_deck() {
    sudo -Hu deck env XDG_RUNTIME_DIR="/run/user/$uid" DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus" "$@"
}
loginctl enable-linger deck
systemctl start "user@$uid.service"
lima=/opt/stean/packaged/lima-remote-desktop
as_deck python3 "$lima/dark-theme.py"
install -m 0644 /opt/stean/packaged/lima-remote-desktop-fonts/config/70-lima-monochrome.conf /etc/fonts/conf.d/
install -d -m 0755 /etc/systemd/user /etc/lightdm/lightdm.conf.d
install -d -o deck -g deck -m 0700 "$home/.config/autostart"
cat >/etc/lightdm/lightdm.conf.d/80-stean.conf <<'CONF'
[Seat:*]
autologin-user=deck
autologin-user-timeout=0
user-session=xfce
CONF
cat > "$home/.config/autostart/remote-workspace.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Stean Deck Workstation
Exec=$src/managed-workspace
OnlyShowIn=XFCE;
DESKTOP
chown deck:deck "$home/.config/autostart/remote-workspace.desktop"
cat >/etc/systemd/system/stean-seat.service <<UNIT
[Unit]
Description=Return a logged-out viewer to the dedicated graphical session
After=lightdm.service
[Service]
Type=oneshot
ExecStart=$src/seat-restore
UNIT
cat >/etc/systemd/system/stean-seat.timer <<'UNIT'
[Timer]
OnBootSec=45s
OnUnitInactiveSec=20s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT
unit() {
    local name=$1 command=$2
    cat > "/etc/systemd/user/stean-$name.service" <<UNIT
[Unit]
Description=Stean viewer $name
ConditionUser=deck
StartLimitIntervalSec=0
[Service]
UMask=0077
Restart=always
RestartSec=3
TimeoutStopSec=8
KillMode=control-group
ExecStart=$command
UNIT
}
unit tmux "/usr/bin/tmux -D"
unit workbench "/usr/bin/python3 $src/workbench_monitor.py"
unit terminal "/usr/bin/python3 $src/terminal.py"
unit tunnel "/usr/bin/ssh -NT -o BatchMode=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o ConnectTimeout=7 -o ServerAliveInterval=6 -o ServerAliveCountMax=2 -L 127.0.0.1:13389:127.0.0.1:3389 rdp-left"
unit rdp@ "/usr/bin/python3 $src/rdp.py %i"
unit desktop "/usr/bin/python3 $src/dashboard.py"
cat >>/etc/systemd/user/stean-desktop.service <<UNIT
ExecStartPre=/usr/bin/wmctrl -m
ExecStartPre=-$src/desktop-preferences
UNIT
cat >>/etc/systemd/user/stean-workbench.service <<'UNIT'
[Unit]
Wants=stean-tmux.service
After=stean-tmux.service
[Install]
WantedBy=default.target
UNIT
cat >>/etc/systemd/user/stean-terminal.service <<'UNIT'
ExecStartPre=/usr/bin/tmux has-session -t =remote-ssh
UNIT
cat >>/etc/systemd/user/stean-tmux.service <<'UNIT'
[Install]
WantedBy=default.target
UNIT
systemctl daemon-reload
systemctl enable --now lightdm.service stean-seat.timer
as_deck systemctl --user daemon-reload
marker=/var/lib/stean/managed-viewer
install -d -m 0700 /var/lib/stean
if [[ ${2:-} == --first-boot && ! -e $marker ]]; then
    test -f /opt/stean/.portable-console
    test -f "$home/.config/lima-remote-desktop/targets.env"
    as_deck systemctl --user enable --now stean-tmux stean-workbench
    systemctl set-default graphical.target
    systemctl restart lightdm
    touch "$marker"
elif [[ ! -e $marker ]]; then
    # Retire the old per-login scripts once. A restart of LightDM on the *viewer*
    # is necessary to release their RDP sockets. Never terminate a shared client.
    if as_deck tmux list-clients -t '=remote-ssh' -F '#{client_pid}' 2>/dev/null | awk 'END{exit !(NR>1)}'; then
        echo "Detach additional viewer terminals before first migration" >&2
        exit 1
    fi
    as_deck systemctl --user enable stean-tmux stean-workbench
    touch "$marker"
    # The controller now performs one graceful reboot to replace the old
    # unmanaged dashboard, its background SSH master and per-login tmux.
    echo viewer-migration
else
    as_deck systemctl --user enable --now stean-tmux stean-workbench
    as_deck systemctl --user start stean-desktop
    # Migrate an already logged-in Viewer once. On later upgrades respect an
    # explicit uninstall until Xfce starts the next session.
    if [[ ! -e /var/lib/stean/viewer-controls-seeded ]] &&
       as_deck env DISPLAY=:0 XAUTHORITY="$home/.Xauthority" wmctrl -m >/dev/null 2>&1; then
        as_deck env DISPLAY=:0 XAUTHORITY="$home/.Xauthority" /bin/bash "$src/install-commands"
        as_deck test "$(readlink "$home/.local/bin/stean-viewer" || :)" = "$src/viewer_api.py"
        touch /var/lib/stean/viewer-controls-seeded
    fi
fi
cd "$src"
refresh_unit() {
    local service=$1
    shift
    local stamp="/var/lib/stean/$service.sha256"
    local digest
    # Editing a different service must not disconnect either healthy RDP client.
    local unit_file=$service
    [[ $service != stean-rdp@* ]] || unit_file=stean-rdp@
    digest=$(sha256sum "/etc/systemd/user/$unit_file.service" "$@" | sha256sum | cut -d' ' -f1)
    if [[ -s "$stamp" && $(cat "$stamp") != "$digest" ]]; then
        as_deck systemctl --user try-restart "$service"
    fi
    printf '%s\n' "$digest" > "$stamp"
}
refresh_unit stean-workbench focus_frames.py workbench_monitor.py header.py tones.py /opt/stean/packaged/lima-workbench/*.sh
refresh_unit stean-terminal terminal.py focus_frames.py tones.py ../../monitoring/session_capabilities.py
refresh_unit stean-desktop ../media/panel.py ../media/mixer dashboard.py focus_frames.py ../../monitoring/session_capabilities.py viewer_api.py ../../telemetry/fixtures/viewer/index.json viewer_tiles.py edge_panels.py desktop-preferences tones.py panel.css capture.py "$lima"/{rdp-dashboard-tile.sh,dark-theme.py,desktop-preferences.sh,dashboard-status.py}
refresh_unit stean-rdp@left rdp.py keyring_state.py "$lima"/{bounded-log,secret-service}.py
refresh_unit stean-rdp@right rdp.py keyring_state.py "$lima"/{bounded-log,secret-service}.py
