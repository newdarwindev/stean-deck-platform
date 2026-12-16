#!/bin/bash
set -euo pipefail
role=$1
configure_swap() {
    local name=$1
    local size=$2
    local swap=/var/lib/stean/$name.swap
    install -d -m 0700 /var/lib/stean
    if [[ ! -f $swap ]]; then
        (umask 077; dd if=/dev/zero of="$swap.new" bs=1M count="$size" status=none)
        mkswap "$swap.new" >/dev/null
        mv "$swap.new" "$swap"
    fi
    swapon --noheadings --show=NAME | grep -Fxq "$swap" || swapon "$swap"
    grep -Fq "$swap " /etc/fstab || printf '%s none swap sw 0 0\n' "$swap" >> /etc/fstab
}
if [[ $role == left ]]; then
    configure_swap left 3072
fi
old_ini=$(sha256sum /etc/xrdp/xrdp.ini)
unit_changed=false
old_sessions=$(sha256sum /etc/xrdp/sesman.ini)
if [[ $role == kiosk ]]; then
    for daemon in xrdp xrdp-sesman; do
        dir="/etc/systemd/system/$daemon.service.d"
        install -d "$dir"
        cat > "$dir/stean.conf.new" <<UNIT
[Service]
Type=simple
PIDFile=
RuntimeDirectoryPreserve=yes
ExecStart=
ExecStart=/usr/sbin/$daemon --nodaemon
ExecStop=
UNIT
        if ! cmp -s "$dir/stean.conf.new" "$dir/stean.conf"; then
            mv "$dir/stean.conf.new" "$dir/stean.conf"
            unit_changed=true
        else
            rm "$dir/stean.conf.new"
        fi
    done
    systemctl daemon-reload
    # This seat is reached through xrdp. Reserve memory for its signed-in desktop.
    systemctl disable --now lightdm >/dev/null
    configure_swap kiosk 512
fi
if [[ $role != kiosk ]]; then
    install -d /etc/lightdm/lightdm.conf.d
    cat > /etc/lightdm/lightdm.conf.d/80-stean-target.conf <<'CONF'
[Seat:*]
autologin-user=operator
autologin-user-timeout=0
user-session=xfce
session-wrapper=/usr/local/bin/stean-console-session
CONF
    install -m 0755 /opt/stean/modules/desktop/target/console-session.sh /usr/local/bin/stean-console-session
    systemctl enable lightdm
fi
getent group operator >/dev/null || groupadd operator
id operator >/dev/null 2>&1 || useradd -m -g operator -s /bin/bash operator
if [[ $role == right ]]; then usermod -aG docker operator; fi
install -d -m 0700 /var/lib/stean
if [[ ! -s /var/lib/stean/rdp-pass ]]; then
    (umask 077; openssl rand -hex 24 > /var/lib/stean/rdp-pass)
fi
printf 'operator:%s\n' "$(cat /var/lib/stean/rdp-pass)" | chpasswd
if [[ ! -s /etc/xrdp/stean.crt ]]; then
    openssl req -x509 -newkey rsa:3072 -nodes -days 365 -subj "/CN=$role" \
        -keyout /etc/xrdp/stean.key -out /etc/xrdp/stean.crt 2>/dev/null
fi
chown root:xrdp /etc/xrdp/stean.key
chmod 0640 /etc/xrdp/stean.key
sed -i -e '0,/^port=.*/s//port=3389/' -e 's@^certificate=.*@certificate=/etc/xrdp/stean.crt@' \
    -e 's@^key_file=.*@key_file=/etc/xrdp/stean.key@' /etc/xrdp/xrdp.ini
if [[ $role == left ]]; then
    sed -i '0,/^port=3389/s//port=tcp:\/\/127.0.0.1:3389/' /etc/xrdp/xrdp.ini
fi
cat > /home/operator/.xsession <<'SH'
#!/bin/sh
export KUBECONFIG="$HOME/.kube/config"
export K3S_CONFIG_FILE=/dev/null
export XDG_CACHE_HOME="$HOME/.cache/xrdp"
unset DBUS_SESSION_BUS_ADDRESS
exec dbus-run-session -- xfce4-session
SH
chown operator:operator /home/operator/.xsession
chmod 0755 /home/operator/.xsession
if [[ $role == kiosk ]]; then
    sed -i -e 's/^KillDisconnected=.*/KillDisconnected=true/I' -e 's/^DisconnectedTimeLimit=.*/DisconnectedTimeLimit=60/I' /etc/xrdp/sesman.ini
else
    sed -i -e 's/^KillDisconnected=.*/KillDisconnected=false/I' -e 's/^DisconnectedTimeLimit=.*/DisconnectedTimeLimit=0/I' /etc/xrdp/sesman.ini
fi
systemctl enable xrdp
if $unit_changed || [[ $(sha256sum /etc/xrdp/sesman.ini) != "$old_sessions" || $(sha256sum /etc/xrdp/xrdp.ini) != "$old_ini" ]]; then
    systemctl restart xrdp-sesman xrdp
else
    systemctl start xrdp
fi
if [[ $role == left ]]; then
    install -d -o operator -g operator -m 0750 /home/operator/.local/share/applications
    cat > /home/operator/.local/share/applications/stean-dashboards.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Stean Dashboards
Exec=/usr/bin/python3 /opt/stean/modules/monitoring/left/browser.py
Icon=web-browser
Categories=System;Monitor;
DESKTOP
    chown operator:operator /home/operator/.local/share/applications/stean-dashboards.desktop
    cat > /home/operator/.local/share/applications/stean-device-usage.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Usage by device
Exec=/usr/bin/python3 /opt/stean/modules/monitoring/left/usage_panel.py
Icon=utilities-system-monitor
Categories=System;Monitor;
DESKTOP
    cat > /home/operator/.local/share/applications/stean-local-usage.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Local Codex usage
Exec=/usr/bin/xfce4-terminal --title "Local Codex usage" --execute /bin/bash /opt/stean/modules/telemetry/local-usage.sh
Icon=utilities-terminal
Categories=System;Monitor;
DESKTOP
    chown operator:operator /home/operator/.local/share/applications/stean-{device,local}-usage.desktop
    install -d -o operator -g operator /home/operator/.config/systemd/user
    cat > /home/operator/.config/systemd/user/stean-kiosk.service <<'UNIT'
[Unit]
Description=Nested kiosk on the active left desktop
[Service]
EnvironmentFile=%t/stean-kiosk.env
ExecStart=/bin/bash /opt/stean/modules/desktop/kiosk-client.sh
Restart=on-failure
RestartSec=3
UNIT
    uid=$(id -u operator)
    if [[ -S /run/user/$uid/bus ]]; then
        sudo -Hu operator env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user daemon-reload
        for id in $(loginctl list-sessions --no-legend | awk '$3=="operator" {print $1}'); do
            [[ $(loginctl show-session "$id" -p Service --value) == xrdp-sesman ]] || continue
            [[ $(loginctl show-session "$id" -p State --value) == active ]] || continue
            display=$(loginctl show-session "$id" -p Display --value)
            sudo -Hu operator env DISPLAY="$display" XDG_RUNTIME_DIR="/run/user/$uid" bash /opt/stean/modules/desktop/start-kiosk.sh
        done
    fi
fi
install -d -m 700 -o operator -g operator /home/operator/.config/autostart
cat > /home/operator/.config/autostart/stean.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Monitoring workspace
Exec=/bin/bash /opt/stean/modules/monitoring/target-session.sh
OnlyShowIn=XFCE;
DESKTOP
chown -R operator:operator /home/operator/.config
if [[ $role != kiosk ]]; then
    console_config=/home/operator/.config/stean-console
    install -d -m 0700 -o operator -g operator "$console_config" "$console_config/autostart"
    install -m 0644 -o operator -g operator /home/operator/.config/autostart/stean.desktop "$console_config/autostart/stean.desktop"
    systemctl start lightdm
fi
