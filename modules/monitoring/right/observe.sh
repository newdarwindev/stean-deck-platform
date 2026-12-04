#!/bin/bash
set -euo pipefail
export KUBECONFIG="$HOME/.kube/config" K3S_CONFIG_FILE=/dev/null
base=/opt/stean/modules/monitoring/right
kube='kubectl --context=local --request-timeout=4s'
if ! tmux has-session -t '=observe' 2>/dev/null; then
    tmux new-session -d -s observe -x 120 -y 48 -n Overview "watch -tn 5 '$kube get nodes; $kube get pods -A'"
    tmux split-window -dv -t observe:Overview "watch -tn 5 'docker ps -a --format \"{{.Names}} {{.Status}}\"'"
    tmux split-window -dh -t observe:Overview.1 "watch -tn 5 'podman ps -a'"
    tmux split-window -dv -t observe:Overview.2 "watch -tn 5 'systemctl list-units --all sdp-slot* k3s.service docker.service stean-*'"
    tmux select-layout -t observe:Overview tiled
    tmux new-window -d -t observe -n K9s "k9s --kubeconfig $KUBECONFIG --context local --readonly -A --request-timeout 5s --refresh 5"
    tmux new-window -d -t observe -n Docker lazydocker
    tmux new-window -d -t observe -n Host btop
    tmux new-window -d -t observe -n Storage "watch -tn 10 'df -h; python3 $base/disk-status.py'"
    tmux split-window -dv -t observe:Storage 'iostat -dm -y 5'
    tmux new-window -d -t observe -n Logs 'journalctl -f -n 20 -u k3s -u docker -u "sdp-slot*" -u "stean-*"'
    tmux split-window -dv -t observe:Logs 'journalctl --user -f -n 20'
fi
if [[ $(tmux display -p -t observe:Overview '#{window_panes}') == 4 ]]; then
    tmux split-window -dv -t observe:Overview.3 "watch -tn 5 'systemctl --user list-units --all stean-*'"
    tmux select-layout -t observe:Overview tiled
fi
titles=('K3s nodes / pods' 'Docker' 'Rootless Podman' 'System services' 'User services')
for i in "${!titles[@]}"; do tmux select-pane -t "observe:Overview.$i" -T "${titles[i]}"; done
tmux set -t observe mouse on
for win in $(tmux list-windows -t observe -F '#{window_id}'); do
    tmux set -w -t "$win" remain-on-exit on
    tmux set-hook -w -t "$win" pane-died 'run-shell -b -d 12 "tmux -S #{q:socket_path} respawn-pane -t #{hook_pane}"'
done
tmux set -w -t observe:Overview pane-border-status top
tmux set -w -t observe:Overview pane-border-format ' #{pane_title} '
exec tmux attach -t '=observe'
