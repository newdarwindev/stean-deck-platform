#!/bin/sh
set -eu
for file in /etc/hosts /etc/cloud/templates/hosts.debian.tmpl; do
    test -f "$file" || continue
    sed -i '/^# stean begin$/,/^# stean end$/d' "$file"
    {
        echo '# stean begin'
        cat /etc/hosts.stean
        echo '# stean end'
    } >> "$file"
done
