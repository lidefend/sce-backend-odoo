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

printf '[demo.load.full] db=%s\n' "$DB_NAME"

printf '[demo.load.full] verify semantic demo authority\n'
bash "$ROOT_DIR/scripts/dev/local_dev_demo_authority_verify.sh"

bash "$ROOT_DIR/scripts/demo/load_release.sh" demo_full
