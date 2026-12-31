#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
export ROOT_DIR

source "$ROOT_DIR/scripts/common/env.sh"
source "$ROOT_DIR/scripts/common/guard_prod.sh"
guard_prod_forbid

if [[ "${ENV:-}" != "dev" || "${DB_NAME:-}" != "sc_clean" || "${ISOLATED_REHEARSAL_DATABASE:-0}" != "1" ]]; then
  echo "[DENY] #1489 project create verification requires the registered local.clean dev profile" >&2
  exit 3
fi
if [[ "${CONFIRM_LOCAL_CLEAN_PROJECT_CREATE_1489:-}" != "RUN_LOCAL_CLEAN_PROJECT_CREATE_1489" ]]; then
  echo "[DENY] confirmation required: CONFIRM_LOCAL_CLEAN_PROJECT_CREATE_1489=RUN_LOCAL_CLEAN_PROJECT_CREATE_1489" >&2
  exit 2
fi
if [[ ! "${SC_SOURCE_REVISION:-}" =~ ^[0-9a-f]{40}$ ]]; then
  echo "[DENY] SC_SOURCE_REVISION must be the complete 40-character source SHA" >&2
  exit 2
fi
fixture_password="${PROJECT_CREATE_1489_PASSWORD:-${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}}"
if [[ -z "$fixture_password" ]]; then
  echo "[DENY] the registered acceptance fixture password is required" >&2
  exit 24
fi

build_sha="${FRONTEND_BUILD_SHA256:-}"
if [[ -z "$build_sha" && -f "$ROOT_DIR/frontend/apps/web/dist-clean/.build-sha256" ]]; then
  build_sha="$(tr -d '[:space:]' < "$ROOT_DIR/frontend/apps/web/dist-clean/.build-sha256")"
fi
if [[ ! "$build_sha" =~ ^[0-9a-f]{64}$ ]]; then
  echo "[DENY] a built clean frontend SHA256 is required" >&2
  exit 2
fi

output_dir="${SC_ACCEPTANCE_OUTPUT_DIR:-$ROOT_DIR/.runtime/project-create-1489/browser}"
mkdir -p "$(dirname "$output_dir")"

if [[ "${PROVISION_LOCAL_CLEAN_PROJECT_MANAGER_1489:-0}" == "1" ]]; then
  SC_ACCEPTANCE_FIXTURE_PASSWORD="$fixture_password" \
  ODOO_SHELL_RUN_ISOLATED=1 DB_NAME=sc_clean \
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" <<'PY'
import os

from odoo.addons.smart_core.security import data_space_provisioning as provisioning

login = "fixture_role_project_manager_1489"
name = "验收项目负责人 1489"
company = env["res.company"].sudo().browse(1)
role_group = env.ref(
    "smart_construction_core.group_sc_role_project_manager",
    raise_if_not_found=False,
)
base_user = env.ref("base.group_user", raise_if_not_found=False)
if not company.exists() or not role_group or not base_user:
    raise RuntimeError("project manager precondition is incomplete")
User = env["res.users"].sudo().with_context(no_reset_password=True)
user = User.search([("login", "=", login)], limit=1)
if user:
    if user.company_id.id != 1 or 1 not in user.company_ids.ids:
        raise RuntimeError("existing acceptance project manager company mismatch")
    if role_group not in user.groups_id or base_user not in user.groups_id:
        raise RuntimeError("existing acceptance project manager role mismatch")
else:
    user = User.create({
        "login": login,
        "name": name,
        "active": True,
        "password": os.environ["SC_ACCEPTANCE_FIXTURE_PASSWORD"],
        "company_id": 1,
        "company_ids": [(6, 0, [1])],
        "groups_id": [(6, 0, [base_user.id, role_group.id])],
    })
enrollment = provisioning.enroll_data_space_identities(env, purpose="test")
env.cr.commit()
print(
    "SC1489_PROJECT_MANAGER_READY uid=%s login=%s company=%s"
    % (user.id, user.login, user.company_id.id)
)
print(
    "SC1489_DATA_SPACE_ENROLLED purpose=test relevant=%s already_effective=%s"
    % (
        login in enrollment.get("enrolled", []),
        login in enrollment.get("already_effective", []),
    )
)
PY
fi

env \
  "SC_ACCEPTANCE_FRONTEND_URL=http://127.0.0.1:18083/t/clean" \
  "SC_ACCEPTANCE_DATABASE=sc_clean" \
  "SC_ACCEPTANCE_LOGIN=fixture_role_project_manager_1489" \
  "SC_ACCEPTANCE_PASSWORD=$fixture_password" \
  "SC_ACCEPTANCE_TARGET_SHA=$SC_SOURCE_REVISION" \
  "SC_ACCEPTANCE_BUILD_SHA256=$build_sha" \
  "SC_ACCEPTANCE_OUTPUT_DIR=$output_dir" \
  "SC_PROJECT_CREATE_WRITE_CONFIRM=CREATE_PROJECT_VIA_FORMAL_INTAKE" \
  node "$ROOT_DIR/scripts/dev/local_clean_project_create_1489_probe.mjs"
