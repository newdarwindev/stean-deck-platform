export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=4 update
apt-get -o Acquire::Retries=4 install -y --no-install-recommends xfce4 xfce4-terminal xorg xserver-xorg-video-all lightdm lightdm-gtk-greeter dbus-x11 xrdp xorgxrdp freerdp2-x11 wmctrl xdotool x11-utils tmux gnome-keyring libsecret-tools libnotify-bin fonts-dejavu-core sudo nftables
