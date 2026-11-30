#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
ENV_FILE="${ENV_FILE:?ENV_FILE is required}"
[[ -f "$ENV_FILE" ]] || { echo "local.dev env file not found: $ENV_FILE" >&2; exit 2; }

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

[[ "${COMPOSE_PROJECT_NAME:-}" == "sc-local-dev" ]] || { echo "expected sc-local-dev" >&2; exit 2; }
[[ "${DB_NAME:-}" == "sc_dev_demo" ]] || { echo "expected sc_dev_demo" >&2; exit 2; }
[[ -n "${SC_DEMO_USER_PASSWORD:-}" ]] || { echo "SC_DEMO_USER_PASSWORD is required" >&2; exit 2; }

resolve_target() {
  DB_NAME="$DB_NAME" bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
    < "$ROOT_DIR/scripts/verify/local_dev_collaboration_realtime_ids.py" \
    | sed -n 's/^LOCAL_DEV_COLLABORATION_REALTIME_JSON=//p' | tail -1
}

target_json="$(resolve_target)"
[[ -n "$target_json" ]] || { echo "realtime collaboration target resolution failed" >&2; exit 1; }
recipient_id="$(
  TARGET_JSON="$target_json" python3 -c 'import json, os; print(json.loads(os.environ["TARGET_JSON"])["recipient"]["id"])'
)"
message_token="codex-collaboration-realtime-$(date -u +%Y%m%dT%H%M%SZ)-$$"
previous_notification_type=""

cleanup() {
  SC_ACCEPTANCE_COLLAB_ACTION=cleanup \
  SC_ACCEPTANCE_COLLAB_RECIPIENT_ID="$recipient_id" \
  SC_ACCEPTANCE_COLLAB_MESSAGE_TOKEN="$message_token" \
  SC_ACCEPTANCE_COLLAB_PREVIOUS_NOTIFICATION_TYPE="$previous_notification_type" \
  DB_NAME="$DB_NAME" \
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/verify/local_dev_collaboration_realtime_fixture.py"
}
trap cleanup EXIT

prepare_output="$(
  SC_ACCEPTANCE_COLLAB_ACTION=prepare \
  SC_ACCEPTANCE_COLLAB_RECIPIENT_ID="$recipient_id" \
  SC_ACCEPTANCE_COLLAB_MESSAGE_TOKEN="$message_token" \
  DB_NAME="$DB_NAME" \
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
      < "$ROOT_DIR/scripts/verify/local_dev_collaboration_realtime_fixture.py"
)"
previous_notification_type="$(
  PREPARE_OUTPUT="$prepare_output" python3 -c '
import json, os
prefix = "LOCAL_DEV_COLLABORATION_REALTIME_FIXTURE="
line = next(row for row in os.environ["PREPARE_OUTPUT"].splitlines() if row.startswith(prefix))
print(json.loads(line[len(prefix):])["previous_notification_type"])
'
)"

FRONTEND_URL="${FRONTEND_URL:-http://127.0.0.1:${NGINX_PORT}/t/demo}" \
COLLABORATION_REALTIME_TARGET="$target_json" \
MESSAGE_TOKEN="$message_token" \
DB_NAME="$DB_NAME" \
E2E_PASSWORD="$SC_DEMO_USER_PASSWORD" \
CANDIDATE_HEAD="${CANDIDATE_GIT_HEAD:-$(git -C "$ROOT_DIR" rev-parse HEAD)}" \
node "$ROOT_DIR/scripts/verify/local_dev_collaboration_realtime_user_journey.mjs"

cleanup
trap - EXIT
