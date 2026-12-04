#!/bin/bash
set -euo pipefail
dir=/opt/stean/modules/desktop/viewer
home=/home/deck
install -d -o deck -g deck "$home/.local" "$home/.local/share" "$home/.local/share/keyrings" "$home/.config" "$home/.local/bin" "$home/.config/autostart" "$home/.config/lima-remote-desktop"
for name in desktop-preferences rdp-dashboard-tile rdp-login-dashboard remote-ssh-session remote-workspace; do
    install -o deck -g deck -m 0700 "$dir/$name" "$home/.local/bin/$name"
done
sudo -Hu deck python3 "$dir/dark-theme.py"
cat > "$home/.config/autostart/remote-workspace.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Isolated desktops
Exec=/home/deck/.local/bin/remote-workspace
OnlyShowIn=XFCE;
DESKTOP
install -d /etc/lightdm/lightdm.conf.d
cat > /etc/lightdm/lightdm.conf.d/80-stean.conf <<'CONF'
[Seat:*]
autologin-user=deck
autologin-user-timeout=0
user-session=xfce
CONF
systemctl enable lightdm
systemctl set-default graphical.target
session=$(loginctl show-seat seat0 -p ActiveSession --value 2>/dev/null || true)
if [[ -z $session || $(loginctl show-session "$session" -p Name --value) != deck ]]; then
    systemctl restart lightdm
else
    systemctl start lightdm
fi
