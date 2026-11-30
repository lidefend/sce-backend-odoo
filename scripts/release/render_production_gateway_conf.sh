#!/usr/bin/env bash
set -euo pipefail

: "${SC_ENTRY_SHARED_SECRET:?SC_ENTRY_SHARED_SECRET must be injected per deployment}"
: "${SC_ENTRY_ROUTE_VERSION:?SC_ENTRY_ROUTE_VERSION must be injected per deployment}"
: "${SC_ROUTE_MAP_FILE:=/etc/nginx/sc-routes/routes.map.conf}"

test -s "${SC_ROUTE_MAP_FILE}" || {
  echo "[production-gateway] route map is missing: ${SC_ROUTE_MAP_FILE}" >&2
  exit 2
}

envsubst '$SC_ENTRY_ROUTE_VERSION $SC_ENTRY_SHARED_SECRET' \
  < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

printf 'window.__SC_RUNTIME_CONFIG__ = Object.freeze({"entryContract":"v2","routeVersion":"%s","namespaces":{"platform":"/platform-admin","tenant":"/t"}});\n' \
  "${SC_ENTRY_ROUTE_VERSION}" > /usr/share/nginx/html/runtime-config.js

nginx -t
exec nginx -g 'daemon off;'
