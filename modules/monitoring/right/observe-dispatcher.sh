#!/bin/bash
set -euo pipefail
nodes="watch -tn 5 'bash /opt/stean/modules/monitoring/right/cluster-pane.sh'"
pods="watch -tn 5 'podman ps -a --format \"{{.Names}}  {{.Status}}\"'"
runners="watch -tn 5 'python3 /opt/stean/modules/runner/view.py; python3 /opt/stean/modules/runner/view.py --repositories'"
if [[ ${1:-} == --reconcile ]]; then
    if tmux has-session -t '=observe' 2>/dev/null; then
        while IFS=$'\t' read -r pane command; do
            case "$command" in
                *'systemctl list-units sdp-slot'*) tmux respawn-pane -k -t "$pane" "$runners" ;;
                *'kubectl get nodes --no-headers'*) tmux respawn-pane -k -t "$pane" "$nodes" ;;
                *'podman ps -a'*)
                    [[ "$command" == *'--format'* ]] || tmux respawn-pane -k -t "$pane" "$pods"
                    ;;
            esac
        done < <(tmux list-panes -t observe:Overview -F $'#{pane_id}\t#{pane_start_command}')
    fi
    exit 0
fi
if ! tmux has-session -t '=observe' 2>/dev/null; then
    tmux new-session -d -s observe -n Overview "$nodes"
    tmux split-window -v -t observe:Overview "watch -tn 5 'docker ps -a --format \"{{.Names}}  {{.Status}}\"'"
    tmux split-window -h -t observe:Overview "$pods"
    tmux split-window -v -t observe:Overview "$runners"
    tmux select-layout -t observe:Overview tiled
    tmux new-window -d -t observe -n K9s 'k9s --readonly -A'
    tmux new-window -d -t observe -n Docker lazydocker
    tmux new-window -d -t observe -n Host btop
    tmux new-window -d -t observe -n Storage 'watch -n 15 df -h'
    tmux split-window -v -t observe:Storage 'iostat -dm 5'
    tmux new-window -d -t observe -n Logs 'journalctl -f -n 20 -u k3s -u docker -u stean-runner'
    tmux split-window -v -t observe:Logs 'journalctl --user -f -n 20'
    tmux set -t observe mouse on
    tmux setw -t observe remain-on-exit on
fi
exec tmux attach -t '=observe'
