#!/bin/bash
set -euo pipefail
role=$1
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
    install -d -m 0700 /var/lib/stean
    swap=/var/lib/stean/kiosk.swap
    if [[ ! -f $swap ]]; then
        (umask 077; dd if=/dev/zero of="$swap.new" bs=1M count=512 status=none)
        mkswap "$swap.new" >/dev/null
        mv "$swap.new" "$swap"
    fi
    swapon --noheadings --show=NAME | grep -Fxq "$swap" || swapon "$swap"
    grep -Fq "$swap " /etc/fstab || printf '%s none swap sw 0 0\n' "$swap" >> /etc/fstab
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
sed -i -e 's/^KillDisconnected=.*/KillDisconnected=true/I' -e 's/^DisconnectedTimeLimit=.*/DisconnectedTimeLimit=60/I' /etc/xrdp/sesman.ini
systemctl enable xrdp
if $unit_changed || [[ $(sha256sum /etc/xrdp/sesman.ini) != "$old_sessions" || $(sha256sum /etc/xrdp/xrdp.ini) != "$old_ini" ]]; then
    systemctl restart xrdp-sesman xrdp
else
    systemctl start xrdp
fi
if [[ $role == left ]]; then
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
