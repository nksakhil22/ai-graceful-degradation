#!/usr/bin/env bash
# Hit the /products/ endpoint through the api-gateway and pretty-print the
# response (status line + all headers + JSON body). Useful for watching the
# fallback chain switch between a healthy upstream and the gateway's
# circuit-broken cache fallback.
#
# Usage:
#   scripts/dev/curl-products.sh                  # one request through the gateway
#   scripts/dev/curl-products.sh 5                # 5 requests (watch breaker trip)
#   GATEWAY=http://localhost:8080 scripts/dev/curl-products.sh
#   PATH_SUFFIX=/123 scripts/dev/curl-products.sh # GET /products/123

set -euo pipefail

GATEWAY="${GATEWAY:-http://localhost:8080}"
URL_PATH="${PATH_SUFFIX:-/}"
COUNT="${1:-1}"

if ! command -v jq >/dev/null 2>&1; then
  PRETTY='python3 -m json.tool'
else
  PRETTY='jq .'
fi

for i in $(seq 1 "$COUNT"); do
  echo "──────────────────────────────  request $i / $COUNT  ──────────────────────────────"
  echo "→ GET ${GATEWAY}/products${URL_PATH}"
  echo

  # -s silent, -i include headers, -w trailing newline for clean parsing
  raw="$(curl -s -i "${GATEWAY}/products${URL_PATH}")"

  # Split headers/body on the first blank line. printf+awk to stay portable.
  headers="$(printf '%s\n' "$raw" | awk 'BEGIN{RS="\r?\n\r?\n"} NR==1')"
  body="$(printf '%s\n' "$raw" | awk 'BEGIN{RS="\r?\n\r?\n"} NR==2')"

  echo "STATUS + HEADERS"
  echo "----------------"
  printf '%s\n' "$headers" | sed 's/\r$//'
  echo

  echo "JSON BODY"
  echo "---------"
  if [ -z "$body" ]; then
    echo "(empty body)"
  else
    # Pretty-print if it parses; otherwise dump raw.
    if printf '%s' "$body" | $PRETTY 2>/dev/null; then
      :
    else
      echo "(non-JSON body)"
      printf '%s\n' "$body"
    fi
  fi
  echo

  if [ "$i" -lt "$COUNT" ]; then
    sleep 0.4
  fi
done
