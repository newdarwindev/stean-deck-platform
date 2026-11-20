#!/bin/bash
set -euo pipefail
cd /var/lib/stean
kubectl apply --server-side -f /opt/stean/modules/workloads/foundation.yaml
python3 /opt/stean/modules/workloads/bootstrap.py
kubectl apply --server-side -f cert-manager.json
kubectl -n cert-manager wait --for=condition=Available deployment --all --timeout=6m
kubectl apply --server-side -f clickhouse-operator.json
kubectl -n clickhouse-operator-system wait --for=condition=Available deployment --all --timeout=6m
for path in langfuse.json homarr.json addons.json; do
    kubectl apply --server-side -f "$path"
done
for binding in langfuse-native-tls:8443:8443 homarr-native-tls:8444:8444 tokscale-gateway:8445:8445 codex-otel-collector:17444:4318; do
    IFS=: read -r svc local_port remote_port <<< "$binding"
    bind=127.0.0.1
    if [[ "$svc" == langfuse-native-tls || "$svc" == tokscale-gateway || "$svc" == codex-otel-collector ]]; then
        bind+=,$(ip -o -4 addr show dev lab0 | awk '{print $4}' | cut -d/ -f1)
    fi
    cat > "/etc/systemd/system/stean-$svc.service" <<UNIT
[Unit]
After=k3s.service
[Service]
ExecStart=/usr/local/bin/kubectl -n stean port-forward --address=$bind svc/$svc $local_port:$remote_port
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
UNIT
    systemctl daemon-reload
    systemctl enable --now "stean-$svc"
done
kubectl -n stean wait --for=condition=Available deployment --all --timeout=15m
