#!/bin/bash
set -eu
export K3S_CONFIG_FILE=/dev/null KUBECONFIG="$HOME/.kube/config"
role=$(hostname -s)
[[ $role != kiosk ]] || exec sh /opt/stean/modules/monitoring/kiosk/start.sh
base=/opt/stean/modules/monitoring
agents() {
    xfce4-terminal --disable-server --title='Codex Agents' --hide-menubar --hide-toolbar --hide-scrollbar \
        -x tmux new-session -A -s codex-agents "watch -tn 5 /opt/stean/modules/monitoring/agents.sh" &
}
if [[ $role == right ]]; then
    conky -c "$base/right/conky.conf" &
    agents
    urxvt -name strix-observe -title 'STRIX OBSERVE' +sb -bg '#101923' -fg '#e2e8f0' -e bash "$base/right/observe.sh" &
else
    agents
    python3 "$base/left/report.py" &
    bash /opt/stean/modules/desktop/start-kiosk.sh &
    if [[ -n ${XRDP_SESSION:-} || ${DISPLAY:-} != :0 ]]; then
        python3 "$base/left/observations.py" &
    else
        conky -c "$base/left/conky.conf" &
        python3 "$base/left/observations.py" &
        surf 'https://localhost:8443/project/conversations/traces' &
        surf 'https://localhost:8443/project/conversations/sessions' &
    fi
fi
last=''
while sleep 1; do
    geom=$(xdotool getdisplaygeometry)
    windows=$(wmctrl -l | awk '/Langfuse Monitor|STRIX OBSERVE|Codex Agents/ {print $1}')
    [[ "$geom$windows" != "$last" ]] || continue
    last="$geom$windows"
    read -r w h <<< "$geom"
    if [[ $role == right ]]; then
        top=$((h/12)); ((top<=68)) || top=68
        ah=$(((h-top-24)*35/100))
        wmctrl -r 'STRIX OBSERVE' -e "0,12,0,$((w-28)),$((h-ah-40))" || true
        wmctrl -r 'Codex Agents' -e "0,12,$((h-ah-12)),$((w-28)),$((ah-26))" || true
    else
        ah=$((h*22/100)); ((ah<=224)) || ah=224
        wmctrl -r 'Langfuse Monitor' -e "0,8,8,$((w*76/100)),$((h-ah-74))" || true
        wmctrl -r 'Codex Agents' -e "0,24,$((h-ah-24)),$((w-52)),$((ah-26))" || true
    fi
done
