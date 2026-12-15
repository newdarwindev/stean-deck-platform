#!/bin/bash
set -euo pipefail
umask 077
state="$HOME/.local/state/stean/offline-usage"
install -d -m 0700 "$state"
args=(--die-with-parent --unshare-all --new-session --clearenv
      --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64
      --proc /proc --dev /dev --tmpfs /tmp --dir /report --dir /report/.codex
      --bind "$state" /report/.config/tokscale
      --setenv HOME /report --setenv PATH /usr/bin --setenv LANG C.UTF-8
      --setenv TERM "${TERM:-xterm-256color}" --setenv CODEX_HOME /report/.codex
      --setenv TOKSCALE_CONFIG_DIR /report/.config/tokscale
      --setenv TOKSCALE_PRICING_CACHE_ONLY 1 --setenv DO_NOT_TRACK 1)
for source in sessions archived_sessions; do
    path="$HOME/.codex/$source"
    if [[ -d "$path" && ! -L "$path" ]]; then
        args+=(--ro-bind "$path" "/report/.codex/$source")
    fi
done
case "${1:-tui}" in
    tui) report=(--client codex) ;;
    json) report=(--client codex --json) ;;
    monthly|hourly) report=("$1" --client codex --json) ;;
    *) exit 2 ;;
esac
exec bwrap "${args[@]}" --chdir /report -- /usr/local/bin/tokscale --offline --no-spinner "${report[@]}"
