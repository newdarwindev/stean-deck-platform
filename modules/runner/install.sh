#!/bin/bash
set -euo pipefail
cd /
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
systemctl enable sdp-slot@0 sdp-slot@2
systemctl restart sdp-slot@0 sdp-slot@2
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
bash /opt/stean/modules/runner/provider.sh
