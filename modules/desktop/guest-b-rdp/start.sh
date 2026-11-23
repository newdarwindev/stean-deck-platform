#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 3 || ! $3 =~ ^[1-9][0-9]{0,4}$ ]]; then
  printf 'Usage: %s BAZZITE_LAN_IPV4 WINPURR_LAN_IPV4 DURATION_SECONDS\n' "$0" >&2
  exit 2
fi
bind_address=$1
winpurr_address=$2
duration=$3
python3 - "$bind_address" "$winpurr_address" <<'PY'
import ipaddress
import sys

addresses = [ipaddress.IPv4Address(value) for value in sys.argv[1:]]
if addresses[0] == addresses[1] or any(
    address.is_unspecified or address.is_loopback or address.is_multicast
    or address == ipaddress.IPv4Address("255.255.255.255")
    for address in addresses
):
    sys.exit("Specify two distinct unicast LAN addresses.")
PY

source_dir=$(cd "$(dirname "$0")" && pwd)
state=${SDP_STATE:-$HOME/.local/state/stean-deck-platform}
stage=$state/lab-b-rdp
source_socket=$state/viewer/display.sock
test -S "$source_socket"
socket_mode=$(stat -c %a "$source_socket")
if (( 8#$socket_mode & 077 )); then
  printf 'The viewer socket must be owner-only.\n' >&2
  exit 1
fi

install -d -m 700 "$stage"
exec 9>"$stage/start.lock"
flock -n 9
if systemctl --user is-active --quiet stean-lab-b-rdp; then
  printf 'The Stean Guest B service is already running.\n' >&2
  exit 1
fi
if [[ -n $(ss -H -ltn '( sport = :13390 or sport = :13391 )') ]]; then
  printf 'A Guest B RDP port is already in use.\n' >&2
  exit 1
fi
if ! podman image exists localhost/stean-lab-b-rdp:noble; then
  podman build -t localhost/stean-lab-b-rdp:noble "$source_dir"
fi

install -m 600 "$source_dir/start-mirror.sh" "$source_dir/xrdp.ini" "$stage/"
trap 'rm -f "$stage/password" "$stage/key.pem"' EXIT
openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 2 \
  -subj '/CN=Stean Deck Lab B' -addext 'subjectAltName=IP:127.0.0.1' \
  -keyout "$stage/key.pem" -out "$stage/cert.pem"
openssl rand -base64 6 > "$stage/password"
openssl x509 -in "$stage/cert.pem" -noout -fingerprint -sha256 | cut -d= -f2 > "$stage/cert-pin"
printf '%s\n' "$(( $(date +%s) + duration ))" > "$stage/expires"
systemd-run --user --collect --unit=stean-lab-b-rdp --property=Type=exec --property="RuntimeMaxSec=${duration}s" \
  /bin/bash "$source_dir/serve.sh" "$stage" "$source_socket" "$bind_address" "$winpurr_address"
trap - EXIT
printf 'Session binding directory: %s\n' "$stage"
