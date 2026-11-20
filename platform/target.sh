#!/bin/bash
set -euo pipefail
target=${TARGET_HOST:-bazzite}
[[ "$target" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]]
root=$(cd "$(dirname "$0")"/.. && pwd)
local_state=${SDP_BUILD_STATE:-$root/.state/controller}
remote_src=.local/src/stean-deck-platform
remote_state=.local/state/stean-deck-platform
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes "$target" 'test -c /dev/kvm && grep -qx ID=bazzite /etc/os-release'
python3 "$root/modules/workloads/render.py" "$local_state/input" "$local_state/manifests"
ssh "$target" "umask 077; mkdir -p $remote_src $remote_state/manifests"
rsync -a --exclude=.git --exclude=.state --exclude=__pycache__ "$root/" "$target:$remote_src/"
rsync -a "$local_state/manifests/" "$target:$remote_state/manifests/"
ssh "$target" "cd $remote_src && make deploy"
