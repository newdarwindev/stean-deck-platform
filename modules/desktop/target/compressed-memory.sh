#!/bin/bash
# The retained Kali seats have small working sets only when inactive. Give
# cold anonymous pages a bounded, RAM-only home so WebKit and K3s binaries stay
# resident. Never select a disk or reuse another service's zram device.
set -euo pipefail
umask 077
test "$(id -u)" = 0
test -f /opt/stean/.persistent-workstation
case "$(hostname -s)" in
    left) size=1024 ;;
    right) size=768 ;;
    *) exit 2 ;;
esac
cd /run
exec 9>stean-zram.lock
flock -x 9
# The Kali cloud disk advertises 8 MiB read-ahead. A handful of small journal
# and binary reads can then evict most executable pages on these small VMs.
queue=/sys/block/vda/queue/read_ahead_kb
if [[ $(findmnt -no SOURCE /) == /dev/vda1 && -w "$queue" ]] && (( $(cat "$queue") > 128 )); then
    [[ -e stean-original-read-ahead ]] || cat "$queue" > stean-original-read-ahead
    echo 128 >"$queue"
fi
if [[ -s stean-zram.device ]]; then
    dev=$(cat stean-zram.device)
    [[ "$dev" =~ ^/dev/zram[0-9]+$ ]]
    awk -v dev="$dev" '$1==dev{found=1} END{exit !found}' /proc/swaps
    exit
fi
# Keep general-purpose installations and a changed swap policy untouched.
config=/var/lib/rancher/k3s/agent/etc/kubelet.conf.d
mapfile -t files < <(find "$config" -maxdepth 1 -name '*.conf' -type f)
[[ ${#files[@]} == 1 && "${files[0]}" == "$config/00-k3s-defaults.conf" ]]
grep -qx 'failSwapOn: false' "${files[0]}"
if awk 'NR>1{active=1} END{exit !active}' /proc/swaps; then
    echo 'Existing swap is managed outside Stean. Leaving it unchanged.'
    exit 0
fi
modprobe zram num_devices=0
id=$(cat /sys/class/zram-control/hot_add)
[[ "$id" =~ ^[0-9]+$ ]]
dev=/dev/zram$id
sys=/sys/block/zram$id
for _ in {1..50}; do [[ -b $dev ]] && break; sleep .1; done
[[ -b "$dev" && "$(cat "$sys/disksize")" == 0 ]]
[[ "$(cat "$sys/dev")" == "$(lsblk -dn -o MAJ:MIN "$dev" | tr -d ' ')" ]]
if grep -qw zstd "$sys/comp_algorithm"; then
    echo zstd >"$sys/comp_algorithm"
fi
echo "$((size*1024*1024))" > "$sys/disksize"
mkswap --quiet -L stean-zram "$dev"
swapon -p 100 "$dev"
printf '%s\n' "$dev" > stean-zram.device
