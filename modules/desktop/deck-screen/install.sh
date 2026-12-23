#!/usr/bin/env bash
# Run on the Bazzite host as the GNOME desktop user.
set -euo pipefail
cd -- "$(dirname -- "$0")"
desktop_home=$(realpath -- "$HOME")
if (( EUID == 0 )) || [[ ! $desktop_home =~ ^/[a-zA-Z0-9_./-]+$ ]]; then
    echo "Run as the desktop user with a standard home directory." >&2
    exit 1
fi
if [[ ! -x /usr/bin/xdotool ]] || ! /usr/bin/python3 -IB -c 'from Xlib import X, Xatom, Xutil, display'; then
    echo "Bazzite workspace controls need xdotool and python3-xlib." >&2
    exit 1
fi

# Select the physical gamepad interface. The virtual hidraw client has no serial.
serial=
for device in /sys/bus/hid/devices/0003:28DE:1205.*; do
    [[ -r $device/uevent ]] || continue
    grep -qx 'HID_PHYS=.*/input2' "$device/uevent" || continue
    serial=$(sed -n 's/^HID_UNIQ=//p' "$device/uevent")
    [[ $serial =~ ^[a-zA-Z0-9]+$ ]] && break
done
if [[ ! $serial =~ ^[a-zA-Z0-9]+$ ]]; then
    echo "No built-in Steam Deck gamepad found." >&2
    exit 1
fi
sudo test -r "/sys/kernel/debug/hid/${device##*/}/events" || {
    echo "The kernel HID debug event stream is unavailable." >&2
    exit 1
}

unit=deck-screen-toggle.service
rendered=$(mktemp)
trap 'rm -f -- "$rendered"' EXIT
sed -e "s|@UID@|$EUID|g" -e "s|@GID@|$(id -g)|g" \
    -e "s|@HOME@|$desktop_home|g" -e "s|@SERIAL@|$serial|g" "$unit.in" > "$rendered"
install -Dm755 deck-screen-toggle.py "$desktop_home/.local/bin/deck-screen-toggle.py"
sudo install -m644 "$rendered" "/etc/systemd/system/$unit"
sudo systemctl daemon-reload
sudo systemctl enable "$unit"
sudo systemctl restart "$unit"
