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

## Candidate deployment and user acceptance

The exact fix candidate `f5f18830654fc115d044107f54549f0a8bee8ced`
was deployed directly to the practice tenant through the governed candidate
release orchestration with the generated namespace entry, so all three duties
were included:

- `demo`
- `platform_control`
- `customer_tenant_practice`

Practice readback:

- source revision: `f5f18830654fc115d044107f54549f0a8bee8ced`
- frontend build:
  `4b8d42982348d0f1755bc470d146093e1c49c8aa22a279aeeb9de6a0bf28bca8`
- principal: `practice_finance`
- role surface: `finance`
- company: `10` (`Practice 企业`)
- active payment menu:
  `smart_construction_core.menu_sc_user_payment_apply`
- retired menu `menu_payment_request` is not delivered

The real user journey passed:

1. Login succeeded with the finance role and company scope.
2. `财务中心 → 付款申请与审批 → 付款申请` opened
   `/s/entry.smart_construction_core.menu_sc_user_payment_apply?menu_id=564&action_id=886`.
3. The list rendered the `新建`, `批量导入`, `刷新` and `搜索` actions with an
   empty-state list.
4. `新建` opened `/f/payment.request/new` with 30 declared payment-request
   fields, including project, counterparty, settlement basis, amount,
   payee/payer account facts and attachments.
5. No permission errors, Scene-admission errors, route errors, page errors or
   console errors were observed.
6. No business record was saved.

Evidence:

- `.runtime/practice-user-usage-20261208/finance-payment-entry-acceptance.json`
- `.runtime/practice-user-usage-20261208/finance-payment-new-form.json`
- `.runtime/practice-user-usage-20261208/practice_finance-finance-payment_requests-accepted.png`
- `.runtime/practice-user-usage-20261208/practice_finance-payment-new-form.png`

Remote PR integration completed after GitHub Actions recovered:

- PR: #1159
- Reviewed head: `f3d709f80e73180af9b13fe726fbc2fb3f0f48a7`
- Merge commit / current main:
  `bbae4c8704ec10276713f7e503182e937ced7496`
- Required checks on the reviewed head: public guard, frontend release,
  professional quality and merge policy all succeeded.

## Module-baseline closure

The first full owning-class run exposed two baseline defects that the focused
single-test target had not executed:

- the unreachable-action regression still built the retired
  `menu_payment_request` identity;
- the system-admin menu-configuration fixture did not reach
  `menu_sc_business_config_center` because the final taxonomy load and the
  `ui.menu.config.policy` ACL did not grant the system administrator.

The repair:

- the unreachable-action regression now uses
  `menu_sc_user_payment_apply` /
  `action_payment_request_user_payment_apply`;
- the final `menu_sc_business_config_center` taxonomy load includes
  `smart_core.group_smart_core_admin`;
- `ui.menu.config.policy` has a native system-admin ACL row;
- the permission-truth target now runs the complete
  `TestProjectMemberRoleSurface` family instead of two cherry-picked methods.

Complete class result: PASS, 32 tests
(`.runtime/test-baseline/1796674352094929370/receipt.json`).

Final focused evidence after the baseline corrections:

- `make verify.daily.permission_truth.capability.orm`: PASS, 135 tests
  (`.runtime/test-baseline/1796674556123495015/receipt.json`)
- `make ci.local.iteration`: PASS, 16 affected targets
  (`.runtime/frontend-dev-validation/executions/20261207T202056Z-3323128-489208421/receipt.json`)
- `make verify.ci.workflow.contract`: PASS
- `make ci.delivery.freeze.prepare`: PASS

The finance product tree accepted at `f5f188306` is unchanged by these
baseline-only system-admin/menu corrections. The pending final PR head includes
the accepted product tree plus these validation fixes and the acceptance record.

Remote planner closure:

- `TestProjectMemberRoleSurface` is registered as an independent backend audit
  with its role policy, native menu, menu hierarchy and ACL inputs;
- `addons/smart_core/security/ir.model.access.csv` is now a declared runtime
  input instead of an unmapped planner gap;
- `make verify.ci.precise_selection.unit`: PASS, 230 tests.

## Final main deployment

The daily runtime was normalized from the detached candidate back to main:

- source revision:
  `bbae4c8704ec10276713f7e503182e937ced7496`
- server `HEAD`, `refs/heads/main` and `refs/remotes/origin/main` all equal that
  revision
- product version: `1.0.0-rc.55`
- frontend build:
  `868574f3b742666aec1b9359d2ff0dd2a244bab2e1846958f37258e22543653c`
- duties upgraded: `demo`, `platform_control`,
  `customer_tenant_practice`
- release orchestration: PASS, 11/11 steps
- verified pre-upgrade recovery points:
  platform control 4,155 restore entries, demo 22,951 and practice 23,162

Final `practice_finance` acceptance on main passed:

- login and finance role surface
- `财务中心 → 付款申请与审批 → 付款申请`
- list actions and empty state rendered
- `新建付款申请` rendered 30 declared fields
- no permission, Scene, route, page or console errors
- no business record saved

Final evidence:

- `.runtime/final-acceptance/daily-deployed/release/main/bbae4c8704ec10276713f7e503182e937ced7496/release.json`
- `.runtime/practice-user-usage-20261208/finance-payment-entry-acceptance.json`
- `.runtime/practice-user-usage-20261208/practice_finance-payment-new-form-accepted.png`
