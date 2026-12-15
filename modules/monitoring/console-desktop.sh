#!/bin/bash
set -eu
export K3S_CONFIG_FILE=/dev/null KUBECONFIG="$HOME/.kube/config"
role=$(hostname -s)
[[ $role != kiosk ]] || exec sh /opt/stean/modules/monitoring/kiosk/start.sh
base=/opt/stean/modules/monitoring
if [[ -z ${XRDP_SESSION:-} ]] && ! xrandr --listmonitors | grep -qE '[[:space:]]rdp[0-9]+$'; then
    exec python3 "$base/console.py" "$role"
fi
for panel in $(xfconf-query -c xfce4-panel -p /panels | awk '/^[0-9]+$/'); do
    xfconf-query -c xfce4-panel -p "/panels/panel-$panel/disable-struts" -n -t bool -s true
    xfconf-query -c xfce4-panel -p "/panels/panel-$panel/autohide-behavior" -n -t uint -s 2
done
runtime=${XDG_RUNTIME_DIR:-/run/user/$UID}
if ! tmux show-options -sv exit-empty >/dev/null 2>&1; then
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" systemd-run --user --collect \
        --unit=stean-monitor-tmux --property=ExitType=cgroup \
        --setenv="KUBECONFIG=$KUBECONFIG" --setenv="K3S_CONFIG_FILE=$K3S_CONFIG_FILE" \
        tmux start-server \; set-option -s exit-empty off || true
    for attempt in {1..15}; do
        tmux show-options -sv exit-empty >/dev/null 2>&1 && break
        sleep 0.2
    done
fi
bash "$base/pane-recovery.sh" codex-agents &

agents() {
    xfce4-terminal --disable-server --title='Codex Agents' --hide-menubar --hide-toolbar --hide-scrollbar \
        -x bash -c 'tmux new-session -d -s codex-agents "watch -tn 5 /opt/stean/modules/monitoring/agents.sh" 2>/dev/null || :; tmux set-window-option -t codex-agents remain-on-exit on; exec tmux attach -t =codex-agents' &
}
if [[ $role == right ]]; then
    conky -c "$base/right/console.conf" &
    agents
    bash "$base/pane-recovery.sh" observe &
    urxvt -name strix-observe -title 'STRIX OBSERVE' +sb -bg '#101923' -fg '#e2e8f0' -e bash "$base/right/observe-dispatcher.sh" &
else
    agents
    python3 "$base/left/report.py" &
    bash /opt/stean/modules/desktop/start-kiosk.sh &
    python3 "$base/left/console_monitor.py" --rdp &
fi
exec python3 "$base/layout.py" "$role"
