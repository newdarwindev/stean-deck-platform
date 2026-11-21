#!/bin/sh
set -eu
sed -i '/^# stean begin$/,/^# stean end$/d' /etc/hosts
{
    echo '# stean begin'
    cat /etc/hosts.stean
    echo '# stean end'
} >> /etc/hosts
