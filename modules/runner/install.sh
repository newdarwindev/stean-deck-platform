#!/bin/bash
set -euo pipefail
command -v qemu-system-x86_64
command -v cpio
root=/var/lib/stean/runner
mkdir -p "$root"/{image,ledger}
work=$(mktemp -d "$root/image/ramfs.XXXXXX")
trap 'rm -rf "$work"' EXIT
mkdir -p "$work"/{bin,proc,sys,dev,work}
install -m 755 /bin/busybox "$work/bin/busybox"
install -m 755 /opt/stean/modules/runner/init "$work/init"
(cd "$work"; find . -print0 | cpio --null -o --format=newc 2>/dev/null) | gzip -1 > "$root/image/initramfs.tmp"
mv "$root/image/initramfs.tmp" "$root/image/initramfs.gz"
ln -sfn "/boot/vmlinuz-$(uname -r)" "$root/image/kernel"
cat > /etc/systemd/system/sdp-slot@.service <<'UNIT'
[Unit]
Description=Isolated synthetic runner slot %i
[Service]
ExecStart=/usr/bin/qemu-system-x86_64 -name stean-slot-%i -machine q35,accel=kvm:tcg -smp 1 -m 256 -nodefaults -display none -serial stdio -nic none -kernel /var/lib/stean/runner/image/kernel -initrd /var/lib/stean/runner/image/initramfs.gz -append "console=ttyS0 rdinit=/init panic=-1 quiet"
Restart=on-failure
NoNewPrivileges=true
ProtectHome=true
ProtectSystem=strict
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now sdp-slot@0 sdp-slot@2
