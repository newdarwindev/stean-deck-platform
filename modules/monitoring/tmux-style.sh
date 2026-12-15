#!/bin/bash
set -eu
session=$1
tmux set -t "$session" mouse on \; \
    set -t "$session" status on \; \
    set -t "$session" status-style 'bg=#15273c,fg=#b2c8e1' \; \
    set -t "$session" status-left-length 25 \; \
    set -t "$session" status-left " #[fg=#69d0ff,bold]$2 #[default] " \; \
    set -t "$session" status-right '#{?#{e|>=:#{client_width},100},#[fg=#a4bbd6]Alt+1…4  workspaces   ,}#[fg=#7ce2bd]%H:%M UTC ' \; \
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
        set -w -t "$win" window-status-current-format '#[bg=#265877,fg=#ffffff,bold] #I #W #[default]' \; \
        set -w -t "$win" pane-active-border-style 'fg=#53c6ff' \; \
        set -w -t "$win" pane-border-style 'fg=#314660'
done
