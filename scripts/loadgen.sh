#!/usr/bin/env bash
# T3.5 (Bhavana): steady, mixed traffic for the dashboards when running the app outside the cluster.
# Usage: ./scripts/loadgen.sh [URL] [SLEEP]     e.g. ./scripts/loadgen.sh http://localhost:8000 0.3
# Mix per loop: GET + POST order (201); every 10th: /api/slow (latency); every 25th: unknown product (400).
URL=${1:-http://localhost:8000}
SLEEP=${2:-0.3}
products=(book laptop phone headphones keyboard)
i=0
echo "Sending traffic to $URL (Ctrl+C to stop)"
while true; do
  p=${products[$((i % 5))]}
  curl -s -o /dev/null "$URL/api/orders"
  curl -s -o /dev/null -X POST -H 'Content-Type: application/json' \
       -d "{\"product\":\"$p\",\"quantity\":1}" "$URL/api/orders"
  (( i % 10 == 0 )) && curl -s -o /dev/null "$URL/api/slow"
  (( i % 25 == 0 )) && curl -s -o /dev/null -X POST -H 'Content-Type: application/json' \
       -d '{"product":"car"}' "$URL/api/orders"
  i=$((i + 1))
  sleep "$SLEEP"
done
