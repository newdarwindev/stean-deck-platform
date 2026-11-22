#!/bin/bash
# Preserve the cloud kernel as a recovery entry while selecting a graphical kernel.
set -euo pipefail
selected=
while read -r image; do
    version=${image#/boot/vmlinuz-}
    if modinfo -k "$version" virtio_gpu >/dev/null 2>&1; then
        selected=$version
        break
    fi
done < <(printf '%s\n' /boot/vmlinuz-* | sort -Vr)
if [[ -z "$selected" ]]; then
    echo 'Installed kernels have no virtio GPU driver' >&2
    exit 1
fi
entry=$(awk -F"'" -v kernel="$selected" '
  /^submenu / && $4 ~ /^gnulinux-advanced-/ { parent=$4 }
  /^[[:space:]]+menuentry / && index($4, "gnulinux-" kernel "-advanced-") == 1 {
    print parent ">" $4
    exit
  }' /boot/grub/grub.cfg)
[[ "$entry" == gnulinux-advanced-*">"gnulinux-* ]] || {
    echo 'Graphical kernel has no GRUB menu entry' >&2
    exit 1
}
settings=/etc/default/grub.d/90-stean-graphical.cfg
value="GRUB_DEFAULT='$entry'"
if [[ ! -f "$settings" || $(cat "$settings") != "$value" ]]; then
    printf '%s\n' "$value" > "$settings"
    update-grub >&2
fi
printf '%s\n' "$selected"
