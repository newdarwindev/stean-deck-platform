#!/bin/bash
set -euo pipefail
cd /opt/stean/modules
fingerprint=$(find monitoring -type f ! -path '*/__pycache__/*' -print0 | sort -z |
    xargs -0 sha256sum | sha256sum | cut -d' ' -f1)
state=/var/lib/stean/monitoring-desktop.sha256
if [[ -f "$state" && $(cat "$state") == "$fingerprint" ]]; then
    exit 0
fi
for session in $(loginctl list-sessions --no-legend | awk '$3 == "operator" {print $1}'); do
    if [[ $(loginctl show-session "$session" -p Service --value) == xrdp-sesman ]]; then
        loginctl terminate-session "$session"
    fi
done
if [[ $(loginctl show-seat seat0 -p CanGraphical --value) == yes ]]; then
    systemctl try-restart lightdm
fi
printf '%s\n' "$fingerprint" > "$state"
