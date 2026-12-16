export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=4 update
apt-get -o Acquire::Retries=4 install -y --no-install-recommends python3-gi python3-gi-cairo python3-xlib python3-cairo gir1.2-poppler-0.18 fonts-noto-color-emoji xfce4 xfce4-terminal gir1.2-gtk-3.0 gir1.2-vte-2.91 xorg xserver-xorg-video-all xserver-xorg-input-libinput xinput lightdm lightdm-gtk-greeter dbus-x11 xrdp xorgxrdp freerdp2-x11 wmctrl xdotool x11-utils tmux gnome-keyring libsecret-tools libnotify-bin fonts-dejavu-core sudo nftables
