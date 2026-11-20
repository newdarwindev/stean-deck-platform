#!/bin/bash
set -euo pipefail
export PATH=/usr/local/bin:$PATH
role=$1
install -d -m 700 /etc/rancher/k3s
ip=$(ip -o -4 addr show dev lab0 | awk '{print $4}' | cut -d/ -f1)
[[ -n "$ip" ]]
cat > /etc/rancher/k3s/config.yaml <<CONF
node-name: $role
node-ip: $ip
advertise-address: $ip
flannel-iface: lab0
disable:
  - traefik
  - servicelb
write-kubeconfig-mode: "0600"
secrets-encryption: true
CONF
cat > /etc/systemd/system/k3s.service <<'UNIT'
[Unit]
Description=Isolated monitoring K3s node
After=network-online.target
Wants=network-online.target
[Service]
Type=notify
ExecStartPre=/bin/sh -ec 'ip route show default | grep -q . || { ip link show node-default >/dev/null 2>&1 || ip link add node-default type dummy; ip addr replace 192.0.2.1/30 dev node-default; ip link set node-default up; ip route replace default via 192.0.2.2 dev node-default metric 999; }'
ExecStart=/usr/local/bin/k3s server
KillMode=process
Delegate=yes
Restart=on-failure
RestartSec=5
LimitNOFILE=1048576
TasksMax=infinity
TimeoutStartSec=0
[Install]
WantedBy=multi-user.target
UNIT
ln -sfn /usr/local/bin/k3s /usr/local/bin/kubectl
[[ -e /usr/bin/kubectl ]] || ln -s /usr/local/bin/k3s /usr/bin/kubectl
[[ -e /usr/bin/k3s ]] || ln -s /usr/local/bin/k3s /usr/bin/k3s
systemctl daemon-reload
systemctl enable --now k3s
kubectl wait --for=create node/"$role" --timeout=300s
kubectl wait --for=condition=Ready node/"$role" --timeout=300s

bash /opt/stean/modules/workloads/access.sh
