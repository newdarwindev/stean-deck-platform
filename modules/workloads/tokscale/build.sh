#!/bin/bash
set -euo pipefail
module=$(cd "$(dirname "$0")" && pwd)
state=${SDP_STATE:-$HOME/.local/state/stean-deck-platform}/cache
target="$state/tokscale-hub.tar"
[[ ! -s "$target" ]] || exit 0
work=$(mktemp -d "$state/tokscale.XXXXXX")
url=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["archive"]["url"])' "$module/source.lock.json")
curl -fsSL --retry 4 "$url" -o "$work/upstream.tar.gz"
python3 "$module/prepare_source.py" --archive "$work/upstream.tar.gz" --output "$work/tree"
podman build --build-arg BUN_IMAGE=oven/bun@sha256:5acc90a93e91ff07bf72aa90a7c9f0fa189765aec90b47bdbf2152d2196383c0 \
    --tag localhost/stean/tokscale-hub:locked -f "$module/Dockerfile" "$work/tree"
podman save -o "$work/hub.tar" localhost/stean/tokscale-hub:locked
mv "$work/hub.tar" "$target"
