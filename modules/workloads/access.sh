#!/bin/bash
set -euo pipefail
kubectl create serviceaccount dashboard-reader -n default --dry-run=client -o yaml | kubectl apply -f -
kubectl create clusterrolebinding stean-dashboard-reader --clusterrole=view --serviceaccount=default:dashboard-reader --dry-run=client -o yaml | kubectl apply -f -
install -d -o operator -g operator -m 700 /home/operator/.kube
# A dedicated projected service-account configuration stays on this guest.
cat <<YAML | kubectl apply -f -
apiVersion: v1
kind: Secret
metadata:
  name: stean-dashboard-reader
  namespace: default
  annotations:
    kubernetes.io/service-account.name: dashboard-reader
type: kubernetes.io/service-account-token
YAML
for i in {1..30}; do
    token=$(kubectl get secret stean-dashboard-reader -o jsonpath='{.data.token}')
    [[ -n "$token" ]] && break
    sleep 1
done
umask 077
ca=$(kubectl get secret stean-dashboard-reader -o jsonpath='{.data.ca\.crt}')
cat > /home/operator/.kube/config <<CONF
apiVersion: v1
kind: Config
current-context: local
clusters:
- name: local
  cluster:
    server: https://127.0.0.1:6443
    certificate-authority-data: $ca
users:
- name: dashboard
  user:
    token: $(printf %s "$token" | base64 -d)
contexts:
- name: local
  context: {cluster: local, user: dashboard}
CONF
chown operator:operator /home/operator/.kube/config
kubectl apply -f - <<'YAML'
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: stean-host-read
rules:
- apiGroups: [""]
  resources: ["nodes", "persistentvolumes"]
  verbs: ["get", "list", "watch"]
- apiGroups: ["metrics.k8s.io"]
  resources: ["nodes", "pods"]
  verbs: ["get", "list", "watch"]
YAML
kubectl create clusterrolebinding stean-host-read --clusterrole=stean-host-read --serviceaccount=default:dashboard-reader --dry-run=client -o yaml | kubectl apply -f -
