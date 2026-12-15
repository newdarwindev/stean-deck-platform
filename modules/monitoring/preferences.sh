#!/bin/bash
set -eu
role=$(hostname -s)
for _ in {1..60}; do
    wmctrl -m >/dev/null 2>&1 && break
    sleep 0.25
done
# Noninteractive xfdesktop --reload has no accessible window of its own.
NO_AT_BRIDGE=1 bash /opt/stean/modules/desktop/viewer/desktop-preferences || true
xfconf-query -c xfwm4 -p /general/use_compositing -n -t bool -s false
if [[ $role == kiosk ]]; then
    wmctrl -n 1
    exit 0
fi
if [[ $role == right ]]; then
    names=("Observe" "Resources" "Repositories" "KPIs")
else
    names=("Monitor" "Kiosk" "Dashboards" "Console")
fi
props=()
for name in "${names[@]}"; do props+=(-t string -s "$name"); done
xfconf-query -c xfwm4 -p /general/workspace_count -n -t int -s 4
xfconf-query -c xfwm4 -p /general/workspace_names -n -a "${props[@]}"
for n in 1 2 3 4; do
    xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/<Alt>$n" \
        -n -t string -s "wmctrl -s $((n-1))"
done
