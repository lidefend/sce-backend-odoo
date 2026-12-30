#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
export ROOT_DIR

# shellcheck source=../common/env.sh
source "$ROOT_DIR/scripts/common/env.sh"
# shellcheck source=../common/guard_prod.sh
source "$ROOT_DIR/scripts/common/guard_prod.sh"
# shellcheck source=../common/compose.sh
source "$ROOT_DIR/scripts/common/compose.sh"
source "$ROOT_DIR/scripts/common/demo_data_guard.sh"

: "${DB_NAME:?DB_NAME is required}"

guard_prod_forbid
guard_demo_data_scope

# Select exactly one registered profile, independent of ambient STEPS/PROFILE.
profile="${1:-demo_release}"
case "$profile" in
  demo_release|demo_full) ;;
  *) echo "[demo.load.release] unsupported profile" >&2; exit 2 ;;
esac
printf '[demo.load.release] db=%s profile=%s\n' "$DB_NAME" "$profile"

# Render the same Odoo shell program used by the isolated installation audit.
program="$(cd "$ROOT_DIR" && python3 - <<'PY'
from scripts.ops.daily_runtime_database_duty import DEMO_SEED_STAGES, demo_seed_program

print(demo_seed_program("smart_construction_demo", DEMO_SEED_STAGES), end="")
PY
)"

compose_dev run --rm -T \
  -e DB_NAME \
  -e SC_ENVIRONMENT \
  -e SC_ALLOW_DEMO_DATA \
  -e SC_DEMO_USER_PASSWORD \
  -e SC_DEMO_SEED_STAGES=release_seed,profile \
  -e SC_DEMO_SEED_PROFILE="$profile" \
  -e PAYMENT_REQUEST_FIXTURE_SCOPE="${PAYMENT_REQUEST_FIXTURE_SCOPE:-submit}" \
  --entrypoint /usr/bin/odoo odoo \
  shell --config="$ODOO_CONF" \
  -d "$DB_NAME" \
  --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" \
  --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/extra-addons,"$ADDONS_EXTERNAL_MOUNT" \
  --no-http --workers=0 --max-cron-threads=0 \
  <<< "$program"

if [ "${DEMO_RESTART_AFTER_LOAD:-1}" = "1" ]; then
  printf '[demo.load.release] restart odoo to refresh ACL/menu caches\n'
  compose_dev up -d --force-recreate "${ODOO_SERVICE:-odoo}"
fi

printf '[demo.load.release] done\n'
