#!/bin/bash
set -euo pipefail
base=/opt/stean/modules/monitoring
# A portable direct console and xrdp can be signed in at once. Only xrdp
# may own the monitoring service and its per-display environment.
if [[ ! -e /opt/stean/.persistent-workstation || ${XDG_CONFIG_HOME:-} == "$HOME/.config/stean-console" ]]; then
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
