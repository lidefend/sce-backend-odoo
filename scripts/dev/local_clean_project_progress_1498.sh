#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
export ROOT_DIR

source "$ROOT_DIR/scripts/common/env.sh"
source "$ROOT_DIR/scripts/common/guard_prod.sh"
guard_prod_forbid

if [[ "${ENV:-}" != "dev" || "${DB_NAME:-}" != "sc_clean" || "${ISOLATED_REHEARSAL_DATABASE:-0}" != "1" ]]; then
  echo "[DENY] #1498 project progress verification requires local.clean/sc_clean" >&2
  exit 3
fi
if [[ "${CONFIRM_LOCAL_CLEAN_PROJECT_PROGRESS_1498:-}" != "RUN_LOCAL_CLEAN_PROJECT_PROGRESS_1498" ]]; then
  echo "[DENY] confirmation required: CONFIRM_LOCAL_CLEAN_PROJECT_PROGRESS_1498=RUN_LOCAL_CLEAN_PROJECT_PROGRESS_1498" >&2
  exit 2
fi
if [[ ! "${SC_SOURCE_REVISION:-}" =~ ^[0-9a-f]{40}$ ]]; then
  echo "[DENY] SC_SOURCE_REVISION must be the complete 40-character source SHA" >&2
  exit 2
fi
if [[ -z "${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" ]]; then
  echo "[DENY] registered acceptance fixture password is required" >&2
  exit 24
fi

build_file="$ROOT_DIR/frontend/apps/web/dist-clean/.build-sha256"
if [[ ! -f "$build_file" ]]; then
  echo "[DENY] clean frontend build fingerprint is missing" >&2
  exit 2
fi
build_sha="$(tr -d '[:space:]' < "$build_file")"
if [[ ! "$build_sha" =~ ^[0-9a-f]{64}$ ]]; then
  echo "[DENY] clean frontend build fingerprint is invalid" >&2
  exit 2
fi

output_dir="${SC_ACCEPTANCE_OUTPUT_DIR:-$ROOT_DIR/.runtime/project-progress-1498/browser}"

resolve_target() {
  ENV=dev ENV_FILE="$ENV_FILE" ROOT_DIR="$ROOT_DIR" DB_NAME="$DB_NAME" \
    COMPOSE_PROJECT_NAME="$COMPOSE_PROJECT_NAME" PROJECT="$COMPOSE_PROJECT_NAME" \
    ODOO_SHELL_RUN_ISOLATED=1 \
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
    < "$ROOT_DIR/scripts/dev/local_clean_project_progress_1498_fixture.py" \
    | sed -n 's/^PROJECT_PROGRESS_1498_TARGET=//p' | tail -1
}

before="$(resolve_target)"
if [[ -z "$before" ]]; then
  echo "[DENY] #1498 clean fixture resolution failed" >&2
  exit 1
fi
acceptance_login="$(
  BEFORE_JSON="$before" python3 - <<'PY'
import json
import os

print(json.loads(os.environ["BEFORE_JSON"])["user"]["login"])
PY
)"

set +e
SC_ACCEPTANCE_FRONTEND_URL="http://127.0.0.1:${NGINX_PORT}/t/clean" \
SC_ACCEPTANCE_DATABASE="$DB_NAME" \
SC_ACCEPTANCE_LOGIN="$acceptance_login" \
SC_ACCEPTANCE_PASSWORD="$SC_ACCEPTANCE_FIXTURE_PASSWORD" \
SC_ACCEPTANCE_TARGET_SHA="$SC_SOURCE_REVISION" \
SC_ACCEPTANCE_BUILD_SHA256="$build_sha" \
SC_ACCEPTANCE_OUTPUT_DIR="$output_dir" \
PROJECT_PROGRESS_1498_TARGET="$before" \
  node "$ROOT_DIR/scripts/dev/local_clean_project_progress_1498_probe.mjs"
status=$?
set -e

after="$(resolve_target)"
if [[ -z "$after" ]]; then
  echo "[DENY] #1498 post-browser clean readback failed" >&2
  exit 1
fi

BEFORE_JSON="$before" AFTER_JSON="$after" BROWSER_STATUS="$status" python3 - <<'PY'
import json
import os

before = json.loads(os.environ["BEFORE_JSON"])
after = json.loads(os.environ["AFTER_JSON"])
status = int(os.environ["BROWSER_STATUS"])
if before.get("fixture_fingerprint") != after.get("fixture_fingerprint"):
    raise SystemExit("#1498 browser changed the foreign-project or unrelated progress fixtures")
if not all(after.get("reader_denied", {}).values()):
    raise SystemExit("#1498 project read role can unexpectedly maintain work packages")
if status == 0:
    work = after.get("target_work") or {}
    progress = after.get("target_progress") or {}
    if (
        work.get("name") != "P4-1498-RUNTIME-WP-20270101"
        or work.get("project_id") != before["project"]["id"]
        or work.get("create_uid") != before["user"]["id"]
    ):
        raise SystemExit(f"#1498 final work package readback drifted: {work}")
    if (
        progress.get("project_id") != before["project"]["id"]
        or progress.get("wbs_id") != work.get("id")
        or progress.get("qty_done") != 2.0
        or progress.get("progress_rate") != 35.0
        or progress.get("state") != "submitted"
        or progress.get("create_uid") != before["user"]["id"]
    ):
        raise SystemExit(f"#1498 final progress readback drifted: {progress}")
    project = after.get("project") or {}
    if (
        project.get("progress_entry_count")
        != project.get("progress_entry_source_count")
        or project.get("progress_rate_latest")
        != project.get("progress_rate_latest_source")
    ):
        raise SystemExit(f"#1500/#1504 final project progress summary drifted: {project}")
    print("[project.progress.1498] final clean readback PASS")
else:
    print("[project.progress.1498] browser failed; fixture integrity preserved")
raise SystemExit(status)
PY
