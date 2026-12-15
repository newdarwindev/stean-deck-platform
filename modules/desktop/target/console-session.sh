#!/bin/sh
export XDG_CONFIG_HOME="$HOME/.config/stean-console"
export XDG_CACHE_HOME="$HOME/.cache/stean-console"
exec /etc/X11/Xsession "$@"
