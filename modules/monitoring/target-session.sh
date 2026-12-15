#!/bin/bash
set -euo pipefail
base=/opt/stean/modules/monitoring
if [[ ! -e /opt/stean/.persistent-workstation ]]; then
    exec bash "$base/console-desktop.sh"
fi

# Xfce in xrdp uses a private session bus. Import only this login's display
# information into the dedicated unit, leaving the user manager bus alone.
umask 077
runtime=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
[[ $DISPLAY =~ ^:[0-9]+(\.[0-9]+)?$ ]]
[[ $(id -un) == operator ]]
tmp=$(mktemp "$runtime/stean-ui.XXXXXX")
printf 'DISPLAY=%s\nXAUTHORITY=%s\nDBUS_SESSION_BUS_ADDRESS=%s\nXDG_CACHE_HOME=%s\n' \
    "$DISPLAY" "${XAUTHORITY:-$HOME/.Xauthority}" "$DBUS_SESSION_BUS_ADDRESS" \
    "${XDG_CACHE_HOME:-$HOME/.cache}" > "$tmp"
mv "$tmp" "$runtime/stean-ui.env"
DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" systemctl --user restart stean-ui.service
