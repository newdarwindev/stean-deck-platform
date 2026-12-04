#!/bin/bash
set -euo pipefail
umask 077
module=$(cd "$(dirname "$0")" && pwd)
if [[ ${1:-} != --configured ]]; then
    exec python3 "$module/../../../platform/run.py" bash "$0" --configured
fi
state=${SDP_STATE:-$HOME/.local/state/stean-deck-platform}/cache
mkdir -p "$state"
target="$state/tokscale-hub.tar"
stamp="$state/tokscale-build.sha256"
image_id="$state/tokscale-config.sha256"
recipe=$(cd "$module" && sha256sum Dockerfile build.sh source.lock.json prepare_source.py overlays/* | sha256sum | cut -d' ' -f1)
if [[ -s "$target" && -s "$image_id" && -f "$stamp" && $(cat "$stamp") == "$recipe" ]]; then exit 0; fi
work=$(mktemp -d "$state/tokscale.XXXXXX")
url=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["archive"]["url"])' "$module/source.lock.json")
curl -fsSL --retry 4 "$url" -o "$work/upstream.tar.gz"
python3 "$module/prepare_source.py" --archive "$work/upstream.tar.gz" --output "$work/tree"
podman build --jobs 1 --memory=2500m --iidfile "$work/id" \
    --build-arg BUN_IMAGE=docker.io/oven/bun@sha256:5acc90a93e91ff07bf72aa90a7c9f0fa189765aec90b47bdbf2152d2196383c0 \
    --tag localhost/stean/tokscale-hub:locked -f "$module/Dockerfile" "$work/tree"
podman save --format docker-archive -o "$work/hub.tar" localhost/stean/tokscale-hub:locked
mv "$work/hub.tar" "$target"
mv "$work/id" "$image_id"
printf '%s\n' "$recipe" > "$stamp"
rm -rf -- "$work"
