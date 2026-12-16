#!/bin/bash
set -euo pipefail

dir=/opt/stean/modules/desktop/viewer
home=/home/deck
for name in desktop-preferences rdp-dashboard-tile rdp-login-dashboard remote-ssh-session remote-workspace; do
    path="$home/.local/bin/$name"
    expected="$dir/$name"
    if [[ -L $path && $(readlink "$path") == "$expected" ]]; then
        continue
    fi
    if [[ -e $path || -L $path ]]; then
        printf 'WARNING: removing stale Viewer launcher copy: %s\n' "$path" >&2
        rm -- "$path"
    fi
    ln -s "$expected" "$path"
    chown -h deck:deck "$path"
done
