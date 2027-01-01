#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
ENV_FILE="${ENV_FILE:?ENV_FILE is required}"

source "$ROOT_DIR/scripts/common/env.sh"
source "$ROOT_DIR/scripts/common/guard_prod.sh"
guard_prod_forbid

if [[ "${ENV:-}" != "dev" || "${COMPOSE_PROJECT_NAME:-}" != "sc-local-dev" \
  || "${DB_NAME:-}" != "sc_dev_demo" || "${ODOO_DBFILTER:-}" != '^sc_dev_demo$' ]]; then
  echo "[DENY] material acceptance 1495 requires local.dev/sc_dev_demo" >&2
  exit 3
fi
if [[ ! "${EXPECTED_HEAD:-}" =~ ^[0-9a-f]{40}$ ]]; then
  echo "[DENY] EXPECTED_HEAD must be the complete 40-character source SHA" >&2
  exit 2
fi
if [[ -z "${SC_DEMO_USER_PASSWORD:-}" ]]; then
  echo "[DENY] SC_DEMO_USER_PASSWORD is required" >&2
  exit 24
fi

build_file="$ROOT_DIR/frontend/apps/web/dist-dev/.build-sha256"
if [[ ! -f "$build_file" ]]; then
  echo "[DENY] current local.dev frontend build fingerprint is missing" >&2
  exit 2
fi
build_sha="$(tr -d '[:space:]' < "$build_file")"
if [[ ! "$build_sha" =~ ^[0-9a-f]{64}$ ]]; then
  echo "[DENY] current local.dev frontend build fingerprint is invalid" >&2
  exit 2
fi

output_dir="${SC_ACCEPTANCE_OUTPUT_DIR:-$ROOT_DIR/.runtime/material-1495/browser}"

resolve_target() {
  ENV=dev ENV_FILE="$ENV_FILE" ROOT_DIR="$ROOT_DIR" DB_NAME="$DB_NAME" \
    COMPOSE_PROJECT_NAME="$COMPOSE_PROJECT_NAME" PROJECT="$COMPOSE_PROJECT_NAME" \
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
    < "$ROOT_DIR/scripts/dev/local_dev_material_acceptance_1495_ids.py" \
    | sed -n 's/^MATERIAL_ACCEPTANCE_1495_TARGET=//p' | tail -1
}

before="$(resolve_target)"
if [[ -z "$before" ]]; then
  echo "[DENY] material acceptance 1495 target resolution failed" >&2
  exit 1
fi

set +e
SC_ACCEPTANCE_FRONTEND_URL="http://127.0.0.1:${NGINX_PORT}/t/demo" \
SC_ACCEPTANCE_DATABASE="$DB_NAME" \
SC_ACCEPTANCE_TARGET_SHA="$EXPECTED_HEAD" \
SC_ACCEPTANCE_BUILD_SHA256="$build_sha" \
SC_ACCEPTANCE_PASSWORD="$SC_DEMO_USER_PASSWORD" \
SC_ACCEPTANCE_OUTPUT_DIR="$output_dir" \
FRONTEND_MATERIAL_ACCEPTANCE_1495_TARGET="$before" \
  node "$ROOT_DIR/scripts/dev/local_dev_material_acceptance_1495_probe.mjs"
status=$?
set -e

after="$(resolve_target)"
BEFORE_JSON="$before" AFTER_JSON="$after" python3 - <<'PY'
import json
import os

before = json.loads(os.environ["BEFORE_JSON"])
after = json.loads(os.environ["AFTER_JSON"])
if before.get("business_fingerprint") != after.get("business_fingerprint"):
    raise SystemExit("material acceptance probe changed the preserved order/acceptance sample")
print("[material.acceptance.1495] preserved sample fingerprint unchanged")
PY

exit "$status"
