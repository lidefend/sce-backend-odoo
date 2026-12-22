# Employee role shortcut route correction

## Identity

- Formal Product Layer: P1
- Layer Target: enterprise employee role-assignment native navigation
- Module: `smart_construction_core`
- Baseline: `b7958108590face44b739a02839c4a920c9837c6`
- Branch: `fix/employee-role-shortcut-route-20261222`

## Problem

The employee form button “查看和调整企业角色” returned an ad-hoc
`ir.actions.act_window` dictionary with no registered Action or bound Menu
identity. The published frontend therefore received the degenerate target
`entry.runtime.menu_0_action_0`, rendered an unrecoverable 409 state, and could
not reach the assignment form.

The published “企业业务角色 → 企业角色分配” route uses the existing
`action_user_role_assignment` Action bound to `menu_user_role_assignment` and
completes the same business operation normally.

## Correction

Reuse the existing published Action and Menu identities while preserving the
employee-specific domain, runtime-management context and custom assignment
views. No new Action, menu, role, ACL or frontend fallback is introduced.
The returned native Action also carries the installed Menu XMLID so the
execution route is generated from the stable published entry identity rather
than from runtime database IDs.

## Verification

The unique installed-fact ORM asserts that the shortcut response carries the
installed `action_user_role_assignment` and `menu_user_role_assignment`
identities and resolves to the same stable Scene identity as the published
native entry. It also verifies the employee domain, the custom tree/form views
and the runtime-management context.

- `make verify.product.fact_closure.orm`: `1/1 VERIFIED` using
  `smart_construction_scene` as the installation template
  (`.runtime/test-baseline/1797889516447419012/receipt.json`).
- `make local.clean.upgrade MODULE=smart_construction_core`: passed on the
  disposable `sc_clean` acceptance environment.
- Browser acceptance: logged in as the business configuration administrator,
  opened the published employee list, opened “验收员工乙”, clicked
  “查看和调整企业角色”, and reached
  `entry.smart_construction_core.menu_user_role_assignment`.
- The execution and `ui.contract.v2` intents returned HTTP 200. The assignment
  page rendered the existing `项目经理` row for the target employee with no
  failed requests, console errors or stale-data 409 state
  (`.runtime/employee-role-shortcut-route-browser/receipt.json`).
- The repository commit hook refreshed the two generated convergence reports
  that record the added assertion lines in
  `test_scenario_direct_entry_initialization.py`.

Remote exact-head checks remain pending until the candidate is committed and
published as a PR.
