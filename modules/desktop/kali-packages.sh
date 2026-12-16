export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=4 update
apt-get -o Acquire::Retries=4 install -y --no-install-recommends python3-gi-cairo gir1.2-vte-2.91 fonts-dejavu-core fonts-noto-color-emoji fonts-cantarell fonts-firacode fonts-lato fonts-liberation xfce4 xfce4-terminal xorg xserver-xorg-video-all lightdm lightdm-gtk-greeter xrdp xorgxrdp dbus-x11 tmux conky-all wmctrl xdotool surf btop docker.io podman sysstat jq python3-gi gir1.2-gtk-3.0 python3-xlib python3-cairo smartmontools rxvt-unicode qterminal bubblewrap x11-utils nftables
