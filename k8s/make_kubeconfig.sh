#!/usr/bin/env bash
# Run on cp1 (as a user with admin kubectl) AFTER applying rbac.yaml.
# Builds a kubeconfig that only has the Responder's limited permissions.
#   ./make_kubeconfig.sh [API_SERVER_URL] [OUTPUT_FILE]
set -euo pipefail

NS=demo
SERVER=${1:-https://192.168.15.101:6443}
OUT=${2:-responder.kubeconfig}

TOKEN=$(kubectl -n "$NS" get secret responder-token -o jsonpath='{.data.token}' | base64 -d)
CA=$(kubectl -n "$NS" get secret responder-token -o jsonpath='{.data.ca\.crt}')

if [ -z "$TOKEN" ]; then
  echo "Token not populated yet; wait a few seconds and run again." >&2
  exit 1
fi

cat > "$OUT" <<EOF
apiVersion: v1
kind: Config
clusters:
  - name: lab
    cluster:
      server: $SERVER
      certificate-authority-data: $CA
users:
  - name: responder
    user:
      token: $TOKEN
contexts:
  - name: responder@lab
    context:
      cluster: lab
      user: responder
      namespace: $NS
current-context: responder@lab
EOF
chmod 600 "$OUT"
echo "Wrote $OUT (server $SERVER)"
