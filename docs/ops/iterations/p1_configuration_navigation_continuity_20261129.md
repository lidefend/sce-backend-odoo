# P1 configuration navigation continuity

## Scope

| Field | Value |
| --- | --- |
| Formal Product Layer | P1 construction industry standard |
| Layer Target | scene business selection and authorized scenario-center navigation projection |
| Module | `smart_construction_scene`, `smart_construction_core` |
| Standard vs User-Specific | Construction standard |
| Why Here | Business selection and center enablement belong to Scene; regrouping already-authorized leaves belongs to construction core. |
| Why Not Elsewhere | The frontend must not synthesize a missing menu, and P0 generic delivery must not acquire construction center semantics. |
| Blast Radius | Direct configuration pages that are already authorized and explicitly exempt from business-scenario selection. |

## Observed defect

For `wutao` (`business_config_admin`, company 1), runtime evidence showed all of
the following simultaneously:

- The published product snapshot contains `menu_sc_enterprise_initialization`.
- The role surface authorizes menu/action `715/959`.
- Route authority keeps an `ADMIN_ROUTE` with `delivery_business_config` and
  `delivery_scope=configuration`.
- Final `system.init.navigation.nav` omits the menu.

The omission occurs after route authority is produced. Scenario composition
does not select an unbound direct-exemption menu, while the scenario-center
projection drops every unbound leaf whose center is disabled. The configuration
lifecycle therefore becomes dependent on selecting a business scenario, which
reverses the intended initialization order.

## Required invariant

An already-authorized direct configuration page remains navigable while its
business center is disabled. This path may retain an authorized entry; it may
not manufacture one, and it may not revive ordinary business pages.

## Status

- Local repository identity: `74d855ffd5a56bede5c283f813a0b9296d4f9cf3`
- Branch: `fix/p1-configuration-navigation-continuity-20261129`
- Runtime evidence source: governed read-only `sc_demo` duty, user `wutao`, company 1
- Demo rebuild: PASS through `make daily.runtime.database.duty.recreate`
  - duty: `demo`
  - project: `sc-demo-dev`
  - database: `sc_demo`
  - recovery point verified before drop
  - seed profile: `demo_full`
  - report: `.runtime/final-acceptance/daily-deployed/database-duty-recreate.json`
- Fresh browser readback: PASS
  - `wutao` remains `business_config_admin`
  - product configuration contains “企业初始化”
  - the enterprise-initialization page loads after login
- Focused ORM: PASS, 20 tests
- Scenario-center projection guard: PASS, 12 tests
- `make ci.local.iteration`: PASS, 7 affected targets
  - receipt: `.runtime/frontend-dev-validation/executions/20261128T234020Z-535695-587442032/receipt.json`
- First local iteration exposed one consumer regression: unselected shared menus
  disappeared from composition diagnostics. The fix now distinguishes that
  diagnostic-only unselected shape from the unbound direct-configuration
  exemption; `verify.navigation.publication_consumers.unit` passed 105 tests on
  recovery.
- Owning module baselines: `deferred_remote` on the exact PR head
- Implementation and regression evidence: local targeted passed; generated
  evidence preparation, exact-head PR integration and deployment are pending.
- Generated evidence was reviewed: only the deterministic source-line counts in
  `complexity_budget_report.md` and `split_plan_queue.md` changed.
