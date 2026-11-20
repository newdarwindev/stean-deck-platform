#!/bin/bash
set -euo pipefail
if ! tmux has-session -t '=observe' 2>/dev/null; then
    tmux new-session -d -s observe -n Overview "watch -tn 5 'kubectl get nodes --no-headers; kubectl get pods -A --no-headers'"
    tmux split-window -v -t observe:Overview "watch -tn 5 'docker ps -a --format \"{{.Names}}  {{.Status}}\"'"
    tmux split-window -h -t observe:Overview "watch -n 5 'podman ps -a'"
    tmux split-window -v -t observe:Overview "watch -n 5 'systemctl list-units sdp-slot* k3s.service docker.service'"
    tmux select-layout -t observe:Overview tiled
    tmux new-window -d -t observe -n K9s 'k9s --readonly -A'
    tmux new-window -d -t observe -n Docker lazydocker
    tmux new-window -d -t observe -n Host btop
    tmux new-window -d -t observe -n Storage 'watch -n 15 df -h'
    tmux split-window -v -t observe:Storage 'iostat -dm 5'
    tmux new-window -d -t observe -n Logs 'journalctl -f -n 20 -u k3s -u docker -u "sdp-slot*"'
    tmux split-window -v -t observe:Logs 'journalctl --user -f -n 20'
    tmux set -t observe mouse on
    tmux setw -t observe remain-on-exit on
fi
exec tmux attach -t '=observe'
