#!/usr/bin/env bash
# T10.1: failure injection for the demo (scenarios S1-S4 in docs/scenarios.md).
# Usage: ./scripts/chaos.sh kill-pod | break-liveness | unready | error-spike [rate] | heal
set -euo pipefail
NS=demo-app
SEL=app.kubernetes.io/name=orders-api

pods()      { kubectl -n "$NS" get pods -l "$SEL" --field-selector=status.phase=Running -o jsonpath='{.items[*].metadata.name}'; }
first_pod() { kubectl -n "$NS" get pods -l "$SEL" --field-selector=status.phase=Running -o jsonpath='{.items[0].metadata.name}'; }

# POST to an endpoint *inside* a specific pod (the slim image has python but no curl)
post() {
  local pod=$1 path=$2 body=${3:-}
  [ -z "$body" ] && body='{}'
  kubectl -n "$NS" exec "$pod" -c orders-api -- python -c '
import sys, urllib.request as u
req = u.Request("http://localhost:8000" + sys.argv[1], data=sys.argv[2].encode(),
                method="POST", headers={"Content-Type": "application/json"})
print(sys.argv[1], "->", u.urlopen(req).read().decode())' "$path" "$body"
}

case "${1:-}" in
  kill-pod)       P=$(first_pod); echo "Deleting pod $P"; kubectl -n "$NS" delete pod "$P" --wait=false ;;
  break-liveness) P=$(first_pod); echo "Breaking liveness on $P"; post "$P" /admin/break-liveness ;;
  unready)        P=$(first_pod); echo "Toggling readiness on $P (run again to restore)"; post "$P" /admin/toggle-ready ;;
  error-spike)    for P in $(pods); do post "$P" /admin/error-rate "{\"rate\": ${2:-0.5}}"; done ;;
  heal)           for P in $(pods); do post "$P" /admin/error-rate '{"rate": 0}'; done ;;
  *) echo "usage: $0 kill-pod|break-liveness|unready|error-spike [rate]|heal"; exit 1 ;;
esac
