#!/usr/bin/env bash
set -euo pipefail

stage=$1
source_socket=$2
bind_address=$3
winpurr_address=$4
jobs=()
cleanup() {
  kill "${jobs[@]}" 2>/dev/null || true
  wait || true
  rm -f "$stage/password" "$stage/key.pem"
}
trap cleanup EXIT
trap 'exit 0' TERM INT

test -S "$source_socket"
podman run --rm --name stean-lab-b-rdp --no-hosts --security-opt label=disable \
  -p 127.0.0.1:13390:3389 \
  -v "$stage:/session:ro" -v "$source_socket:/stean-viewer.sock:ro" \
  localhost/stean-lab-b-rdp:noble /bin/bash /session/start-mirror.sh &
jobs+=("$!")
for try in {1..100}; do
  if ss -H -ltn 'sport = :13390' | grep -q .; then break; fi
  kill -0 "${jobs[0]}"
  sleep .1
done
ss -H -ltn 'sport = :13390' | grep -q .
socat "TCP4-LISTEN:13391,bind=$bind_address,range=$winpurr_address/32,reuseaddr,fork" \
  TCP4:127.0.0.1:13390 &
jobs+=("$!")
wait -n "${jobs[@]}"
