#!/bin/bash
# Run as the left desktop user. Reassign the single client to the new desktop.
set -euo pipefail
runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export XDG_RUNTIME_DIR="$runtime"
[[ ${DISPLAY:-} =~ ^:[0-9]+(\.[0-9]+)?$ ]]
umask 077
tmp=$(mktemp "$runtime/stean-kiosk.XXXXXX")
printf 'DISPLAY=%s\nXAUTHORITY=%s\n' "$DISPLAY" "${XAUTHORITY:-$HOME/.Xauthority}" > "$tmp"
mv "$tmp" "$runtime/stean-kiosk.env"
# Xfce runs on a private session bus in xrdp. Address the user manager directly.
DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" systemctl --user restart stean-kiosk.service
