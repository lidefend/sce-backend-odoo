# Practice Finance Payment Entry Authority 01

## Identity

- Branch: `fix/practice-finance-payment-entry-20261208`
- Baseline: `49241ee7e9f74a222eac7d703e3877f350b7b854`
- Layer: P1 construction finance role navigation
- Runtime: practice tenant `sc_tenant_practice_dev`

## Product failure

The practice finance manager `practice_finance` logged in successfully with the
`finance` role surface, company `10`, finance role groups and finance capability
groups. `payment.request` read/write ACL checks and payment record rules also
passed.

The user could not open `finance.payment_requests`. Native facts showed:

- `smart_construction_core.menu_payment_request` and its parent
  `menu_sc_payment_fact_group` are inactive after the user-acceptance menu
  cleanup.
- The current active native equivalent is
  `smart_construction_core.menu_sc_user_payment_apply` / action 886.
- The P1 finance role surface still named the inactive retired menu.

## Repair boundary

- The finance role consumes
  `smart_construction_core.menu_sc_user_payment_apply`.
- `project_member` and `cost` continue to block the finance payment menu, now
  naming the active native identity.
- The static policy guard fails if finance returns to the retired menu or a
  non-finance role stops blocking the active menu.
- The focused role-surface test proves the active menu is visible to a finance
  role principal and the retired menu is absent.

No ACL, record rule, frontend fallback, persistent Scene row or Scene-to-menu
mapping is added.

## Verification responsibility

| Gate | State | Entry |
| --- | --- | --- |
| Focused role-surface ORM | required | `verify.daily.permission_truth.capability.orm` |
| Static policy guard | required | `verify.construction.policy_maps.unit` |
| Owning module baseline | remote | exact-head PR CI |
| Practice browser readback | required after deployment | real `practice_finance` login and payment Scene |

## Evidence

| Check | Result | Count | Evidence |
| --- | --- | --- | --- |
| Static policy and accessor guards | PASS | 11 | `.runtime/agent-runs/PRACTICE-FINANCE-PAYMENT-ENTRY-AUTHORITY-01-20261208/policy-maps.log` |
| Focused permission truth ORM | PASS | 105 | `.runtime/test-baseline/1796671120293846046/receipt.json` |
| Affected local iteration | PASS | 22 targets | `.runtime/frontend-dev-validation/executions/20261207T192320Z-2864480-953687593/receipt.json` |

Runtime facts before the correction:

- deployed source revision `078a2eb1b5a05f7f245acb766f371979a37d58e6`
- `practice_finance` authenticated in company `10` with role `finance`
- finance role and capability groups, menu/action groups, model ACL and record
  rules were present
- retired menu `menu_payment_request` and its parent
  `menu_sc_payment_fact_group` were inactive
- active replacement `menu_sc_user_payment_apply` / action `886` was visible
  to the finance principal

The real practice browser readback remains required after the corrected main is
deployed.
