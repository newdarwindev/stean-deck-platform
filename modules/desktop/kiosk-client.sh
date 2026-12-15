#!/bin/bash
set -eu
cd "$HOME/.config/stean"
client=$(command -v xfreerdp3 || command -v xfreerdp)
pin=$(cat kiosk.pin)
[[ "$pin" =~ ^([[:xdigit:]]{2}:){31}[[:xdigit:]]{2}$ ]] || exit 1
for attempt in {1..20}; do wmctrl -m >/dev/null 2>&1 && break; sleep 0.25; done
wmctrl -n 4
while xset q >/dev/null 2>&1; do
    mode=(/f)
    if [[ -e /opt/stean/.persistent-workstation ]]; then
        read -r width height < <(xdotool getdisplaygeometry)
        mode=("/size:$((width-4))x$((height-4))" /dynamic-resolution)
    fi
    "$client" /v:kiosk /u:operator /t:'Isolated kiosk' "/cert:fingerprint:sha256:$pin" \
        /from-stdin:force "${mode[@]}" -clipboard /log-level:WARN < kiosk.pass &
    child=$!
    for attempt in {1..30}; do wmctrl -r 'Isolated kiosk' -t 1 && break; sleep 0.25; done
    wait "$child" || true
    sleep 5
done
