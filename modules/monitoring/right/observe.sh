#!/bin/bash
set -euo pipefail
export KUBECONFIG="$HOME/.kube/config" K3S_CONFIG_FILE=/dev/null
base=/opt/stean/modules/monitoring/right
if ! tmux has-session -t '=observe' 2>/dev/null; then
    tmux new-session -d -s observe -x 128 -y 36 -n Overview "exec python3 $base/observer.py cluster"
    tmux split-window -dh -t observe:Overview "exec python3 $base/observer.py runtime"
    tmux new-window -d -t observe -n K9s "exec k9s --kubeconfig $KUBECONFIG --context local --readonly -A --request-timeout 5s --refresh 5"
    tmux new-window -d -t observe -n Docker 'exec lazydocker'
    tmux new-window -d -t observe -n Host 'exec btop'
    tmux new-window -d -t observe -n Storage "exec python3 $base/observer.py storage"
    tmux new-window -d -t observe -n Logs "exec python3 $base/observer.py logs"
fi
version=$(sha256sum "$base/observer.py" "$base/../terminal_view.py" | sha256sum | cut -d' ' -f1)
old=$(tmux show-options -qv -t observe @stean_observer_version)
if [[ -n $old && $old != "$version" ]]; then
    while read -r pane command; do
        if [[ $command == "exec python3 $base/observer.py "* ]]; then
            tmux respawn-pane -k -t "$pane"
        fi
    done < <(tmux list-panes -s -t '=observe' -F '#{pane_id} #{pane_start_command}')
fi
tmux set -t observe @stean_observer_version "$version"
bash "$base/../tmux-style.sh" observe "OBSERVE"
exec tmux -u attach -t '=observe'
