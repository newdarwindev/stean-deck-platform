#!/bin/bash
set -euo pipefail
role=$1
getent group operator >/dev/null || groupadd operator
id operator >/dev/null 2>&1 || useradd -m -g operator -s /bin/bash operator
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
export XDG_CACHE_HOME="$HOME/.cache/xrdp"
unset DBUS_SESSION_BUS_ADDRESS
exec dbus-run-session -- xfce4-session
SH
chown operator:operator /home/operator/.xsession
chmod 0755 /home/operator/.xsession
systemctl enable xrdp
systemctl restart xrdp
install -d -m 700 -o operator -g operator /home/operator/.config/autostart
cat > /home/operator/.config/autostart/stean.desktop <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Monitoring workspace
Exec=/bin/bash /opt/stean/modules/monitoring/target-session.sh
OnlyShowIn=XFCE;
DESKTOP
chown -R operator:operator /home/operator/.config
