# Practice First Project 01

## Batch identity

- Goal: `PRACTICE-FIRST-PROJECT-01-20261205`
- Branch: `feature/practice-first-project-20261205`
- Baseline: `01350451cc0f07f011d611690f1628d4d9e7f100`
- Formal Product Layer: P1
- Layer Target: construction enterprise initialization, related-company create scope and project initiation
- Module: `smart_core`, `smart_construction_core`, `smart_construction_scene`
- Standard vs User-Specific: standard product path with Practice runtime choices
- Scope boundary: company `10` in `sc_tenant_practice_dev` only

## Product result

Deliver one real project manager and one started project that can be reopened
from the project ledger after logout/login.

## Handling record

| Step | Actor | Expected | Actual | Status |
| --- | --- | --- | --- | --- |
| 1 | `admin` configuration administrator | Complete enterprise setup and assign the project-manager role | Department `2`, position `1`, user `6`, and 12 tenant default roles materialized; role assignment blocked by a P0 readonly-company create-scope defect | partial |
| 2 | Practice project manager | Create and reopen the first project | Pending | pending |
| 3 | Practice project manager / approver | Submit initiation, approve if required, start project | Pending | pending |

## State boundaries

- Batch: local validation passed; two owning-layer defects fixed and pending integration
- Mainline: P0 related-company create scope and P4 tenant-role materialization fixes pending
- Deployment: existing practice runtime on main `01350451`
- User acceptance: pending

## Findings

- The signed tenant bootstrap previously created the business administrator and
  registration but did not materialize the 12 published product-default
  enterprise roles for the tenant company. Practice therefore had no assignable
  project-manager role.
- `api.data.create` injected the request company into every model's
  `company_id`, including related/readonly fields that generic create-default
  handling intentionally skipped. `sc.user.role.assignment` derives
  `company_id` from its role and rejects an explicit company write, so the
  enterprise role-assignment form returned 403 despite a valid configuration
  administrator and role.
- The backend impact planner had no precise runtime-input mapping for
  `handlers/api_data.py`. The candidate now declares `TestBusinessRole` as the
  exact affected class for that dispatch input; the planner still excludes
  unrelated full configuration audits.
- The Practice account form did not default the personnel “在职” field to true.
  The account itself was active; the journey explicitly edits the personnel
  record to in-service before role assignment.

## Local evidence

- `make verify.business_role.orm`: 64 tests passed.
- `make ci.local.iteration`: selected seven affected targets and passed,
  including smart_core 12-test ORM coverage, bootstrap 10-test unit coverage,
  API execution-boundary, coverage registry, ledger and security scans.
- Iteration receipt:
  `.runtime/frontend-dev-validation/executions/20261204T234228Z-4039867-44047780/receipt.json`.
- Practice bootstrap apply readback reported 12 tenant roles and 12 published
  product-default versions for company `10`.
- New historical pitfalls: `PIT-106` and `PIT-107`.

## Rollback

Disable the project-manager account and role, then remove only the explicitly
created Practice organization, role and project records after owner review.
