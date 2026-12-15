#!/bin/bash
set -euo pipefail
base=/opt/stean/modules/monitoring
if ! tmux has-session -t '=codex-agents' 2>/dev/null; then
    tmux new-session -d -s codex-agents -n Activity -x 110 -y 10 "exec python3 $base/agent_activity.py"
fi
if ! tmux list-windows -t codex-agents -F '#{window_name}' | grep -Fxq Agents; then
    tmux new-window -d -t codex-agents -n Agents "exec bash $base/native-agents.sh"
fi
version=$(sha256sum "$base/agent_activity.py" "$base/terminal_view.py" | sha256sum | cut -d' ' -f1)
old=$(tmux show-options -qv -t codex-agents @stean_activity_version)
if [[ -n $old && $old != "$version" && $(tmux display -p -t codex-agents:Activity '#{pane_start_command}') == "exec python3 $base/agent_activity.py" ]]; then
    tmux respawn-pane -k -t codex-agents:Activity
fi
tmux set -t codex-agents @stean_activity_version "$version"
bash "$base/tmux-style.sh" codex-agents "CODEX  /  $(hostname -s | tr '[:lower:]' '[:upper:]')"
exec tmux -u attach -t '=codex-agents'
