#!/bin/bash
set -eu
session=$1
read -r accent tint border < <(python3 -B /opt/stean/modules/desktop/viewer/tones.py tmux)
tmux set -t "$session" mouse on \; \
    set -t "$session" status on \; \
    set -t "$session" status-style "bg=$tint,fg=#c4d3df" \; \
    set -t "$session" status-left-length 25 \; \
    set -t "$session" status-left " #[fg=$accent,bold]$2 #[default] " \; \
    set -t "$session" status-right '#{?#{e|>=:#{client_width},100},#[fg=#a4bbd6]Alt+1…4  workspaces   ,}#[fg=#86dfc9]%H:%M UTC ' \; \
    set -t "$session" status-interval 5 \; \
    set -t "$session" status-right-length 38 \; \
    set -t "$session" status-justify left \; \
    set -s 'terminal-features[100]' 'xterm-256color:RGB'
for win in $(tmux list-windows -t "$session" -F '#{window_id}'); do
    tmux set -w -t "$win" remain-on-exit on \; \
        set -w -t "$win" remain-on-exit-format 'Restoring panel in 12s…' \; \
        set -w -t "$win" automatic-rename off \; \
        set -w -t "$win" window-status-separator '' \; \
        set -w -t "$win" window-status-format ' #I #W ' \; \
        set -w -t "$win" window-status-current-format "#[bg=$border,fg=$accent,bold] #I #W #[default]" \; \
        set -w -t "$win" pane-active-border-style "fg=$accent" \; \
        set -w -t "$win" pane-border-style "fg=$border"
done
