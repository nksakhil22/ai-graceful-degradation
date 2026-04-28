#!/bin/sh
set -eu

# Generate /config.js at container start so the SPA can read runtime URLs
# via window.__CONFIG__ instead of build-time import.meta.env values.
cat > /usr/share/nginx/html/config.js <<EOF
window.__CONFIG__ = {
  GATEWAY_URL: "${API_GATEWAY_URL:-http://localhost:8080}",
  AGENT_URL: "${AI_AGENT_URL:-/agent}"
};
EOF
