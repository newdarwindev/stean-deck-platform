#!/bin/bash
set -eu
cd "$HOME/.config/stean"
client=$(command -v xfreerdp3 || command -v xfreerdp)
for attempt in {1..20}; do wmctrl -m >/dev/null 2>&1 && break; sleep 0.25; done
wmctrl -n 4
while :; do
    "$client" /v:kiosk /u:operator /t:'Isolated kiosk' "/cert:fingerprint:sha256:$(cat kiosk.pin)" /from-stdin:force /f -clipboard < kiosk.pass &
    child=$!
    for attempt in {1..20}; do wmctrl -r 'Isolated kiosk' -t 1 && break; sleep 0.25; done
    wait "$child" || true
    sleep 5
done
