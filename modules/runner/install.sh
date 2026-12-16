#!/bin/bash
set -euo pipefail
cd /
right=$1
left=$2
command -v qemu-system-x86_64 qemu-img cpio git >/dev/null
root=/var/lib/stean/runner
install -d -m 0700 "$root" "$root/image" "$root/jobs"
install -d -m 0750 -g operator /var/lib/stean-runner-ledger
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work"/{bin,proc,sys,dev,modules}
install -m 755 /bin/busybox "$work/bin/busybox"
install -m 755 /opt/stean/modules/runner/init "$work/init"
number=0
while read -r operation module _; do
    [[ $operation == insmod ]] || continue
    out=$(printf '%s/modules/%02d.ko' "$work" "$number")
    case "$module" in
        *.xz) xz -dc "$module" > "$out" ;;
        *.zst) zstd -dc "$module" > "$out" ;;
        *) cp "$module" "$out" ;;
    esac
    number=$((number + 1))
done < <(for driver in virtio_pci virtio_blk virtio_net; do modprobe --show-depends "$driver"; done | awk '!seen[$2]++')
(cd "$work"; find . -print0 | cpio --null -o --format=newc --quiet) | gzip -1 > "$root/image/initramfs.tmp"
mv "$root/image/initramfs.tmp" "$root/image/initramfs.gz"
ln -sfn "/boot/vmlinuz-$(uname -r)" "$root/image/kernel"
repo="$root/repository"
if [[ ! -d "$repo/.git" ]]; then
    git init --quiet --initial-branch=main "$repo"
fi
printf 'Stean runner checksum input\n' > "$repo/payload.txt"
git -C "$repo" add payload.txt
if ! git -C "$repo" diff --cached --quiet; then
    git -C "$repo" -c user.name=Stean -c user.email=runner@stean.invalid \
        commit --quiet -m 'Add offline checksum and cancellation jobs'
fi
if [[ ! -e "$root/image/base.raw" ]]; then
    truncate -s 1M "$root/image/base.tmp"
    git -C "$repo" show HEAD:payload.txt | dd of="$root/image/base.tmp" conv=notrunc status=none
    mv "$root/image/base.tmp" "$root/image/base.raw"
    chmod 0400 "$root/image/base.raw"
fi
dd if="$root/image/base.raw" bs=512 count=1 status=none | sha256sum | cut -d' ' -f1 > "$root/image/payload.sha256"
printf '%s\n' "$right" "$left" 10.0.2.2 > "$root/image/canaries"
umask 027
python3 /opt/stean/modules/runner/dispatcher.py initialize
chgrp operator /var/lib/stean-runner-ledger/runner.sqlite3
chmod 0640 /var/lib/stean-runner-ledger/runner.sqlite3
install -d /etc/stean
cat > /etc/stean/runner.nft <<'NFT'
destroy table inet stean_runner
table inet stean_runner {
    chain incoming {
        type filter hook input priority -150; policy accept;
        iifname "sdpjob*" counter drop
    }
    chain forwarded {
        type filter hook forward priority -150; policy accept;
        iifname "sdpjob*" counter drop
        oifname "sdpjob*" counter drop
    }
}
NFT
cat > /etc/systemd/system/stean-runner.service <<'UNIT'
[Unit]
Description=Dispatch isolated nested VM jobs
After=network.target stean-network.service
[Service]
ExecStartPre=/usr/sbin/nft -f /etc/stean/runner.nft
ExecStart=/usr/bin/python3 /opt/stean/modules/runner/dispatcher.py serve
ExecStopPost=/bin/sh -c 'for slot in 0 1 2; do ip link show sdpjob$$slot >/dev/null 2>&1 && ip link delete sdpjob$$slot || :; done'
RuntimeDirectory=stean-runner
RuntimeDirectoryMode=0750
UMask=0027
Restart=on-failure
RestartSec=2
NoNewPrivileges=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/var/lib/stean/runner /var/lib/stean-runner-ledger
[Install]
WantedBy=multi-user.target
UNIT
# Upgrade installations that run the former permanent slot instances.
if [[ -f /etc/systemd/system/sdp-slot@.service ]]; then
    systemctl disable --now sdp-slot@0 sdp-slot@2
    rm /etc/systemd/system/sdp-slot@.service
fi
systemctl daemon-reload
systemctl enable stean-runner
systemctl restart stean-runner
bash /opt/stean/modules/runner/provider.sh

# Exercise each container runtime with the same small offline fixture.
content=$(mktemp -d "$root/image/container.XXXXXX")
mkdir -p "$content/bin"
install -m 755 /bin/busybox "$content/bin/busybox"
tar -C "$content" -cf "$root/image/fixture.tar" bin
docker image inspect localhost/stean/fixture:local >/dev/null 2>&1 || docker import "$root/image/fixture.tar" localhost/stean/fixture:local >/dev/null
if ! docker inspect stean-sample >/dev/null 2>&1; then
    docker run -d --name stean-sample --restart unless-stopped --network none localhost/stean/fixture:local /bin/busybox sleep 2147483647
fi
usermod -aG docker operator
runuser -u operator -- bash /opt/stean/modules/monitoring/right/observe.sh --reconcile
install -m 0644 "$root/image/fixture.tar" /var/tmp/stean-fixture.tar
loginctl enable-linger operator
operator_uid=$(id -u operator)
systemctl start "user@$operator_uid.service"
user_podman() { sudo -Hu operator env XDG_RUNTIME_DIR="/run/user/$operator_uid" podman "$@"; }
user_podman image exists localhost/stean/fixture:local || user_podman import /var/tmp/stean-fixture.tar localhost/stean/fixture:local >/dev/null
if ! user_podman container exists stean-sample; then
    user_podman create --network none --name stean-sample localhost/stean/fixture:local /bin/busybox sleep 2147483647
fi
unitdir=/home/operator/.config/systemd/user
install -d -o operator -g operator "$unitdir"
cat > "$unitdir/stean-fixture.service" <<'UNIT'
[Unit]
Description=Rootless offline workload fixture
[Service]
ExecStart=/usr/bin/podman start --attach stean-sample
ExecStop=/usr/bin/podman stop -t 5 stean-sample
Restart=on-failure
[Install]
WantedBy=default.target
UNIT
chown operator:operator "$unitdir/stean-fixture.service"
sudo -Hu operator env XDG_RUNTIME_DIR="/run/user/$operator_uid" systemctl --user daemon-reload
sudo -Hu operator env XDG_RUNTIME_DIR="/run/user/$operator_uid" systemctl --user enable --now stean-fixture
docker save localhost/stean/fixture:local | k3s ctr images import - >/dev/null
cat <<'YAML' | kubectl apply -f -
apiVersion: apps/v1
kind: Deployment
metadata: {name: runner-observer-fixture, namespace: default}
spec:
  replicas: 1
  selector: {matchLabels: {app: runner-observer-fixture}}
  template:
    metadata: {labels: {app: runner-observer-fixture}}
    spec:
      automountServiceAccountToken: false
      containers:
        - name: fixture
          image: localhost/stean/fixture:local
          imagePullPolicy: Never
          command: [/bin/busybox, sleep, "2147483647"]
YAML
