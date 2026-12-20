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

: "${DB_NAME:?DB_NAME is required}"

guard_prod_forbid

printf '[verify.demo.release.seed] db=%s\n' "$DB_NAME"

psql_cmd() {
  compose_dev exec -T db psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 "$@" </dev/null
}

check() {
  local desc="$1"
  local ok_sql="$2"
  local sample_sql="$3"
  if psql_cmd -At -c "$ok_sql" | grep -qx ok; then
    echo "✓ $desc"
    return 0
  fi
  echo "✗ $desc"
  if [ -n "$sample_sql" ]; then
    echo "[sample]"
    psql_cmd -c "$sample_sql" || true
    echo "[/sample]"
  fi
  exit 1
}

check "release seed includes cockpit-ready project set" \
  "select case when count(*) >= 10 then 'ok' else 'cockpit-ready projects < 10' end from project_project where active = true and (coalesce(name->>'zh_CN', name->>'en_US', name::text) like 'DEMO-%' or project_code is not null);" \
  "select id, coalesce(name->>'zh_CN', name->>'en_US', name::text) as name, project_code from project_project where active = true and (coalesce(name->>'zh_CN', name->>'en_US', name::text) like 'DEMO-%' or project_code is not null) order by id;"

cockpit_contracts="from construction_contract c
  join project_project p on p.id=c.project_id
  where p.active and p.project_code is not null
    and ((c.type='out' and c.subject like '%-补充收入合同')
      or (c.type='in' and c.subject like '%-补充支出合同'))"

check "cockpit has running income and expense contracts for the same project" \
  "select case when exists (
    select c.project_id ${cockpit_contracts}
      and c.state in ('running','closed') and c.amount_total > 0
    group by c.project_id having count(distinct c.type) = 2
  ) then 'ok' else 'cockpit contract pair missing' end;" \
  "select c.id, c.project_id, c.subject, c.type, c.state, c.amount_total ${cockpit_contracts} order by c.id;"

cockpit_costs="from project_cost_ledger l
  join project_project p on p.id=l.project_id
  where p.active and p.project_code is not null
    and l.note in ('材料采购','人工费用','机械费用','分包结算')"
check "cockpit has all four cost samples for the same project" \
  "select case when exists (
    select l.project_id ${cockpit_costs} and l.amount > 0
    group by l.project_id having count(distinct l.note) = 4
  ) then 'ok' else 'cockpit cost samples incomplete' end;" \
  "select l.id, l.project_id, l.period, l.amount, l.note ${cockpit_costs} order by l.id;"

cockpit_requests="from payment_request r
  join project_project p on p.id=r.project_id
  join construction_contract c on c.id=r.contract_id and c.project_id=r.project_id
  where p.active and p.project_code is not null
    and r.note in ('节点回款A','节点回款B','分包付款A','材料付款B')"
check "cockpit has four receipts and payments in their declared stages" \
  "select case when exists (
    select r.project_id ${cockpit_requests} and r.amount > 0
      and (
        (r.type='receive' and c.type='out' and c.subject like '%-补充收入合同'
          and ((r.note='节点回款A' and r.state in ('approved','done'))
            or (r.note='节点回款B' and r.state='done')))
        or (r.type='pay' and c.type='in' and c.subject like '%-补充支出合同'
          and r.note in ('分包付款A','材料付款B') and r.state='draft')
      )
    group by r.project_id having count(distinct r.note) = 4
  ) then 'ok' else 'cockpit payment and receipt samples incomplete' end;" \
  "select r.id, r.project_id, r.name, r.note, r.type, r.state, r.amount, c.subject
   ${cockpit_requests} order by r.id;"

check "release role users complete" \
  "select case when count(*) = 6 and bool_and(active) then 'ok' else 'release users missing or inactive' end from res_users where login in ('demo_pm','demo_finance','demo_cost','demo_audit','demo_readonly','svc_e2e_smoke');" \
  "select id, login, active from res_users where login in ('demo_pm','demo_finance','demo_cost','demo_audit','demo_readonly','svc_e2e_smoke') order by login;"

echo "[OK] verify.demo.release.seed done"
