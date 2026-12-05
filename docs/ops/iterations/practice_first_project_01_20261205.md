# Practice First Project 01

## Batch identity

- Goal: `PRACTICE-FIRST-PROJECT-01-20261205`
- Branch: `fix/practice-role-authority-hotfix-20261205`
- Baseline: `1439f8dfbd42afc84afb5e81609a2571168cad4c`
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
| 1 | `admin` configuration administrator | Complete enterprise setup and assign the project-manager role | Department `2`, position `1`, user `6`, 12 tenant roles; assignment `4` activated with source `business_role_assignment:4:version:19`; 10 centers and 43 scenes enabled | passed |
| 2 | Practice project manager | Create and reopen the first project | Project `1` `Practice 首个项目` created through `/s/projects.intake`; reopened from `projects.list`; ledger create resolves through menu `379` to the same initiation form | passed |
| 3 | Practice project manager | Submit initiation and start project | Contract action `action_sc_submit` required and received its declared confirmation; submit and start both returned `execute_button` 200; UI shows 在建 / 立项已通过 and ORM reads `in_progress` / `approved` | passed |

## State boundaries

- Batch: product journey passed; tracked fixes await local iteration and batch review
- Mainline: pending protected PR and exact-head required checks
- Deployment: Practice hotfix on main `1439f8df`; final clean main release pending
- User acceptance: first-project loop passed; contract/finance chain remains the next product batch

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
- Product-default role authority returned a recordset where the group-authority
  sink requires integer IDs, and role-change preview treated optional
  `capability_facts` / `keys` fields as mandatory. Both were fixed and covered by
  the real product-role activation test.
- Full scene hydration could preserve a `TARGET_MISSING` route after action and
  menu XMLIDs had already resolved. The normalizer now repairs that stale route
  without removing the enterprise-start scene carrier.
- The browser submit action is a dangerous Contract V2 action and must execute
  its declared confirmation dialog before `execute_button`. The lifecycle UI
  label is 在建; its ORM value is `in_progress`.

## Local evidence

- `make verify.business_role.orm`: 65 tests passed in isolated database
  `sc_test_0b1290501e7a_aaa2dd43b584`, including product-default role activation.
- `python3 addons/smart_core/tests/test_scene_normalizer_entry_target.py`:
  6 tests passed.
- `python3 addons/smart_construction_scene/tests/test_action_only_scene_semantic_supply.py`:
  66 tests passed.
- `make ci.local.iteration`: selected seven affected targets and passed,
  including smart_core 12-test ORM coverage, bootstrap 10-test unit coverage,
  API execution-boundary, coverage registry, ledger and security scans.
- Iteration receipt:
  `.runtime/frontend-dev-validation/executions/20261204T234228Z-4039867-44047780/receipt.json`.
- Practice bootstrap apply readback reported 12 tenant roles and 12 published
  product-default versions for company `10`.
- New historical pitfalls from the resumed journey: `PIT-106` through `PIT-111`.
- Practice runtime evidence:
  `.runtime/practice-first-project/first-project.json`,
  `project-lifecycle.json`, and `project-lifecycle-final.json`.

## Rollback

Disable the project-manager account and role, then remove only the explicitly
created Practice organization, role and project records after owner review.
