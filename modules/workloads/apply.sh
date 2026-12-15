#!/bin/bash
set -euo pipefail
cd /var/lib/stean
exec 9>/run/stean-claim-move.lock
flock -x 9
if [[ -e /var/lib/stean/claim-moves/langfuse-s3-all-in-one.json ]]; then
    python3 - <<'PYTHON'
import json, subprocess
from pathlib import Path
s=json.loads(Path("/var/lib/stean/claim-moves/langfuse-s3-all-in-one.json").read_text())
if s["phase"] not in ("resumed","rolled-back"):
    raise SystemExit("Retained claim migration is in progress")
if s["phase"]=="resumed":
    claim=json.loads(subprocess.check_output(["kubectl","-n","stean","get","pvc",s["target"],"-o","json"]))
    if claim["metadata"]["uid"]!=s["targetUID"]:
        raise SystemExit("Migrated claim identity changed")
    path=Path("langfuse.json")
    doc=json.loads(path.read_text())
    deploy=next(o for o in doc["items"] if o["kind"]=="Deployment" and o["metadata"]["name"]==s["deployment"])
    volume=next(v for v in deploy["spec"]["template"]["spec"]["volumes"] if v["name"]=="data")
    volume["persistentVolumeClaim"]["claimName"]=s["target"]
    tmp=path.with_suffix(".new")
    tmp.write_text(json.dumps(doc))
    tmp.replace(path)
PYTHON
fi
kubectl apply --server-side -f /opt/stean/modules/workloads/foundation.yaml
python3 /opt/stean/modules/workloads/bootstrap.py
kubectl apply --server-side -f cert-manager.json
kubectl -n cert-manager wait --for=condition=Available deployment --all --timeout=6m
kubectl apply --server-side -f clickhouse-operator.json
kubectl -n clickhouse-operator-system wait --for=condition=Available deployment --all --timeout=6m
for path in langfuse.json homarr.json; do
    kubectl apply --server-side -f "$path"
done
forwards=()
for binding in langfuse-native-tls:8443:8443 homarr-native-tls:8444:8444 tokscale-gateway:8445:8445 codex-otel-collector:17444:4318; do
    IFS=: read -r svc local_port remote_port <<< "$binding"
    forwards+=("stean-$svc.service")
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
kubectl -n stean rollout status deployment/langfuse-web --timeout=15m
systemctl restart stean-langfuse-native-tls
curl -fsS --retry 30 --retry-delay 2 --retry-all-errors --retry-max-time 100 --max-time 10 \
    https://localhost:8443/api/public/ready >/dev/null
python3 /opt/stean/modules/workloads/diagnostics.py
kubectl apply --server-side -f addons.json
for resource in $(kubectl -n stean get sts,deploy -o name); do
    kubectl -n stean rollout status "$resource" --timeout=15m
done
# A service port-forward stays attached to the pod selected at startup.
systemctl restart "${forwards[@]}"
for url in https://localhost:8443/api/public/ready https://localhost:8444/api/health/ready https://localhost:8445/healthz; do
    curl -fsS --retry 30 --retry-delay 2 --retry-all-errors --retry-max-time 100 --max-time 10 "$url" >/dev/null
done
python3 /opt/stean/modules/workloads/archive_project.py
