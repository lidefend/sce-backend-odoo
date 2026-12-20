#!/bin/sh
set -eu

# The production candidate proxy binds requests to its tenant database. Refuse
# to render headers with an empty or missing database identity.
: "${ODOO_DB:?ODOO_DB must be injected per deployment}"

template=/etc/nginx/templates/default.conf.template

# Shared entry templates consume a deployment credential. The production
# candidate template does not; require the secret only when the selected
# template actually contains that placeholder.
if grep -Fq '${SC_ENTRY_SHARED_SECRET}' "$template"; then
  : "${SC_ENTRY_SHARED_SECRET:?SC_ENTRY_SHARED_SECRET must be injected per deployment}"
fi

envsubst '$ODOO_DB $SC_PROXY_DEFAULT_UPSTREAM $SC_PROXY_PLATFORM_UPSTREAM $SC_ENTRY_ROUTE_VERSION $SC_ENTRY_SHARED_SECRET $SC_ENTRY_PLATFORM_STRIP $SC_DECLARED_NAMESPACE_ALIASES' \
  < "$template" \
  > /etc/nginx/conf.d/default.conf

# Batch C: the runtime contract names namespaces, never a database.  The entry
# decides the namespace from the path; the frontend only consumes it.
printf 'window.__SC_RUNTIME_CONFIG__ = Object.freeze({"entryContract":"v2","routeVersion":"%s","namespaces":{"platform":"/platform-admin","tenant":"/t"}});\n' \
  "${SC_ENTRY_ROUTE_VERSION:-}" > /usr/share/nginx/html/runtime-config.js

exec /usr/sbin/nginx -g 'daemon off;'
