#!/bin/bash
set -euo pipefail
cd "$HOME"
export KUBECONFIG="$HOME/.kube/config" K3S_CONFIG_FILE=/dev/null
exec python3 /opt/stean/modules/monitoring/right/observe.py
