#!/bin/bash
set -eu
session=$1
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/stean-tmux-$UID-$session.lock"
flock -n 9 || exit 0
declare -A first_dead=()
while sleep 2; do
    while read -r pane dead; do
        [[ -n "$pane" ]] || continue
        if [[ "$dead" == 0 ]]; then
            unset 'first_dead[$pane]'
        elif [[ -z ${first_dead[$pane]+known} ]]; then
            first_dead[$pane]=$SECONDS
        elif ((SECONDS - first_dead[$pane] >= 12)); then
            tmux respawn-pane -t "$pane" || true
            unset 'first_dead[$pane]'
        fi
    done < <(tmux list-panes -s -t "=$session" -F '#{pane_id} #{pane_dead}' 2>/dev/null || true)
done
