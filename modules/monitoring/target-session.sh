#!/bin/bash
set -eu
export K3S_CONFIG_FILE=/dev/null KUBECONFIG="$HOME/.kube/config"
role=$(hostname -s)
[[ $role != kiosk ]] || exec sh /opt/stean/modules/monitoring/kiosk/start.sh
base=/opt/stean/modules/monitoring
if [[ ! -e /opt/stean/.persistent-workstation ]]; then
    exec bash "$base/console-desktop.sh"
fi
agents() {
    while xset q >/dev/null 2>&1; do
        xfce4-terminal --disable-server --title='Codex Agents' --hide-menubar --hide-toolbar --hide-scrollbar \
        -x env DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus" tmux new-session -A -s codex-agents "watch -tn 5 /opt/stean/modules/monitoring/agents.sh"
        sleep 12
    done
}
if [[ $role == right ]]; then
    names=("Observe" "Resources" "Repositories" "KPIs")
else
    names=("Monitor" "Kiosk" "Browsers" "Console")
fi
props=()
for name in "${names[@]}"; do props+=(-t string -s "$name"); done
xfconf-query -c xfwm4 -p /general/workspace_count -s 4
xfconf-query -c xfwm4 -p /general/workspace_names -n -a "${props[@]}"
agents &
if [[ $role == right ]]; then
    urxvt -name strix-observe -title 'STRIX OBSERVE' +sb -bg '#101923' -fg '#e2e8f0' -e bash "$base/right/observe.sh" &
    for title in Resources 'Repositories and Actions' 'Engineering KPIs'; do
        python3 "$base/right/panel.py" "$title" &
    done
else
    python3 "$base/left/report.py" &
    bash /opt/stean/modules/desktop/start-kiosk.sh &
    python3 "$base/left/observations.py" &
    python3 "$base/left/browsers.py" 2 &
    python3 "$base/right/panel.py" "Console resources" &
fi
exec python3 "$base/layout.py"
