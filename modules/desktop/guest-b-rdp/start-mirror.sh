#!/usr/bin/env bash
set -euo pipefail

export DISPLAY=:42
jobs=()
cleanup() {
  kill "${jobs[@]}" 2>/dev/null || true
  wait || true
}
trap cleanup EXIT
trap 'exit 0' TERM INT

Xvfb "$DISPLAY" -screen 0 1920x1200x24 -nolisten tcp &
jobs+=("$!")
for try in {1..50}; do
  if xdpyinfo >/dev/null 2>&1; then break; fi
  sleep .1
done
xdpyinfo >/dev/null
socat TCP-LISTEN:5901,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/stean-viewer.sock &
jobs+=("$!")
for try in {1..50}; do
  if ss -H -ltn 'sport = :5901' | grep -q .; then break; fi
  sleep .1
done
vncviewer -FullScreen=1 -ViewOnly=1 -AcceptClipboard=0 -SendClipboard=0 \
  -RemoteResize=0 -Shared=1 -ReconnectOnError=0 127.0.0.1::5901 &
jobs+=("$!")
x11vnc -display "$DISPLAY" -rfbport 5905 -listen 127.0.0.1 -noipv6 \
  -passwdfile /session/password -viewonly -shared -forever -noremote \
  -noclipboard -noprimary -nosetclipboard -nosetprimary &
jobs+=("$!")
for try in {1..50}; do
  if ss -H -ltn 'sport = :5905' | grep -q .; then break; fi
  sleep .1
done
mkdir -p /run/xrdp
/usr/sbin/xrdp --nodaemon --config /session/xrdp.ini &
jobs+=("$!")
wait -n "${jobs[@]}"
