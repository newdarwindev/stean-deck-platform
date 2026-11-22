#!/bin/bash
set -euo pipefail
home=/var/lib/stean-claim-volume
path=/var/lib/rancher/k3s/storage
vg=stean_claims
lv=/dev/$vg/storage
image=$home/pv.img
install -d -m 0700 "$home" "$path"
if findmnt --mountpoint "$path" >/dev/null; then
    test "$(findmnt -n --mountpoint "$path" -o SOURCE)" = /dev/mapper/stean_claims-storage
    exit
fi
# During a migration kubelet must never be allowed to write into the original tree.
if systemctl is-active --quiet k3s.service; then
    echo "Claims mount requires an idle Kubernetes node" >&2
    exit 1
fi
if [[ ! -e "$image" ]]; then
    (umask 077; truncate -s 116G "$image")
fi
loop=$(losetup --find --show --nooverlap "$image")
if ! pvs --devices "$loop" "$loop" >/dev/null 2>&1; then
    # A provisioned image is never reinitialised.
    test ! -e "$home/provisioned"
    pvcreate --devices "$loop" -y "$loop"
fi
if ! vgs --devices "$loop" "$vg" >/dev/null 2>&1; then
    test ! -e "$home/provisioned"
    vgcreate --devices "$loop" "$vg" "$loop"
fi
if ! lvs --devices "$loop" "$vg/data" >/dev/null 2>&1; then
    test ! -e "$home/provisioned"
    lvcreate --devices "$loop" -L 112G --poolmetadatasize 128M --thinpool data "$vg"
fi
if ! lvs --devices "$loop" "$vg/storage" >/dev/null 2>&1; then
    test ! -e "$home/provisioned"
    lvcreate --devices "$loop" -V 116G -T "$vg/data" -n storage
fi
vgchange --devices "$loop" -ay "$vg"
filesystem=$(blkid -s TYPE -o value "$lv" || :)
if [[ -z "$filesystem" ]]; then
    test ! -e "$home/provisioned"
    mkfs.ext4 -q -m 0 -E nodiscard "$lv"
fi
test "$(blkid -s TYPE -o value "$lv")" = ext4
touch "$home/provisioned"
stage=$(mktemp -d /run/stean-claim-volume.XXXXXX)
cleanup() {
    if mountpoint -q "$stage"; then umount "$stage"; fi
    rmdir "$stage"
}
trap cleanup EXIT
mount "$lv" "$stage"
if [[ ! -f "$stage/.stean-volume-v1" ]]; then
    cp -a "$path/." "$stage/"
    # Compare every existing claim without following embedded symlinks.
    shopt -s dotglob nullglob
    for item in "$path"/*; do
        diff -qr --no-dereference -- "$item" "$stage/${item##*/}"
    done
    sync -f "$stage"
    touch "$stage/.stean-volume-v1"
    sync -f "$stage"
fi
umount "$stage"
mount "$lv" "$path"
