#!/bin/bash
set -euo pipefail
base=/opt/stean/modules/monitoring
# Do not inherit a launcher lock in a tmux server, terminal or client.
if [[ ${1:-} != --setup ]]; then
    flock -o -w 15 "$XDG_RUNTIME_DIR/stean-agents.lock" bash "$0" --setup
    exec tmux -u attach -t '=codex-agents'
fi
if ! tmux has-session -t '=codex-agents' 2>/dev/null; then
    tmux new-session -d -s codex-agents -n Activity -x 110 -y 10 "exec python3 $base/agent_activity.py"
fi
if ! tmux list-windows -t codex-agents -F '#{window_name}' | grep -Fxq Activity; then
    tmux new-window -d -t codex-agents -n Activity "exec python3 $base/agent_activity.py"
fi
if ! tmux list-windows -t codex-agents -F '#{window_name}' | grep -Fxq Agents; then
    tmux new-window -d -t codex-agents -n Agents "exec bash $base/native-agents.sh"
fi
version=$(sha256sum "$base/agent_activity.py" "$base/terminal_view.py" | sha256sum | cut -d' ' -f1)
old=$(tmux show-options -qv -t codex-agents @stean_activity_version)
if [[ -n $old && $old != "$version" && $(tmux display -p -t codex-agents:Activity '#{pane_start_command}') == *"exec python3 $base/agent_activity.py"* ]]; then
    tmux respawn-pane -k -t codex-agents:Activity
fi
tmux set -t codex-agents @stean_activity_version "$version"
bash "$base/tmux-style.sh" codex-agents "CODEX  /  $(hostname -s | tr '[:lower:]' '[:upper:]')"
# This only migrates a managed Agents pane stopped at the initial hook gate.
# Never restart an active conversation or a user-created shell.
if [[ $(tmux show-options -qv -t codex-agents @stean_native) != 1 ]]; then
    target=codex-agents:Agents
    if [[ $(tmux display -p -t "$target" '#{pane_start_command}') == *"exec bash $base/native-agents.sh"* ]] &&
       tmux capture-pane -p -t "$target" | grep -Fq 'Hooks need review'; then
        tmux respawn-pane -k -t "$target"
    fi
    tmux select-window -t "$target"
    tmux set -t codex-agents @stean_native 1
fi
