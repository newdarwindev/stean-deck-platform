#!/bin/bash
# Run locally on each endpoint. Only identity.crt is exchanged.
set -euo pipefail
umask 077
config=/etc/stean-deck-live
case "$#" in
    2) [[ $1 == bazzite && $2 =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || exit 2
       usage=serverAuth
       san="IP:$2" ;;
    1) [[ $1 == strix ]] || exit 2
       usage=clientAuth
       san=DNS:strix-listener ;;
    *) echo "Usage: sudo bash $0 bazzite SERVER_IPV4 | strix" >&2; exit 2 ;;
esac

install -d -o root -g root -m 0755 "$config"
for file in identity.key identity.crt; do
    if [[ -e $config/$file || -L $config/$file ]]; then
        echo "Refusing to overwrite $config/$file" >&2
        exit 1
    fi
done
stage=$(mktemp -d "$config/new.XXXXXXXX")
trap 'rm -f "$stage/key" "$stage/cert" && rmdir "$stage"' EXIT
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc \
    -days 730 -subj "/CN=deck-live-$1" -addext "subjectAltName=$san" \
    -addext "basicConstraints=critical,CA:FALSE" \
    -addext "keyUsage=critical,digitalSignature" \
    -addext "extendedKeyUsage=$usage" \
    -keyout "$stage/key" -out "$stage/cert"
install -m 0600 "$stage/key" "$config/identity.key"
install -m 0644 "$stage/cert" "$config/identity.crt"
openssl x509 -in "$config/identity.crt" -noout -enddate -fingerprint -sha256
