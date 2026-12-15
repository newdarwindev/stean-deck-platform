#!/bin/bash
set -euo pipefail
kubectl --request-timeout=3s get nodes --no-headers | awk '{ print $1, $2 }'
kubectl --request-timeout=3s get pods -A --no-headers |
    awk 'NR <= 8 { printf "%-12.12s %-35.35s %s\n", $1, $2, $4 }
         END { if (NR > 8) printf "+%d more pods\n", NR-8 }'
