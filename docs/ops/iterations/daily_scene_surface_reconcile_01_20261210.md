# Daily Scene Surface Reconcile 01

## Observed Failure

Daily release from `180aba4140aaf2e25790c943eae2aef3cadafdda` to
`6bfd69fa197ab781771d442617d37897b854c94e` completed code sync, product
version preparation, frontend build, and all three duty stack refreshes.
`duty-upgrade` then failed closed for `sc_demo` and
`sc_tenant_practice_dev`:

`产品办理能力存在未场景化入口：accounting.foundation`

## Root Cause

`import_scenario_product_surface()` was a first-install-only seed. Existing
databases retained the old `account.menu_action_account_form` entry in the
`accounting.foundation` scenario after the maintained XML surface replaced it
with four accounting foundation menus. The policy projection therefore could
not produce a Scene key for the stale menu.

Scene definitions are product facts and must converge on upgrade. Tenant
enablement remains a separate fact.

## Change

- Reconcile maintained scenario identity fields from the XML surface.
- Upsert declared entries and remove stale entries only inside maintained
  scenarios present in that surface.
- Preserve custom scenarios not present in the maintained surface.
- Extend the sole product fact closure test to create a stale entry, run the
  reconciliation, and assert the exact XML-declared entry set.

## Verification

- `make verify.product.fact_closure.orm`
  - PASS, 1 test
  - `0 failed, 0 error(s) of 1 tests`
  - `CONFIG_FACT_ALIGNMENT` result `matched`
  - obligations: `database_installation`,
    `installed_facts_to_generated_contract`
  - receipt: `.runtime/test-baseline/1796878313503197295/receipt.json`

## Release Recovery

- Platform control upgraded successfully.
- `demo` and `customer_tenant_practice` failed before commit; their registry
  transactions rolled back.
- Verified recovery points were created before upgrade:
  - `sc_demo`: `/data/backups/daily-demo-dev/sc_demo-20261210T044210Z-4affaab1/database.dump`
  - `sc_tenant_practice_dev`: recovery point recorded in `duty-upgrade.json`
  - `sc_platform_control`: `/data/backups/daily-platform-control/sc_platform_control-20261210T044156Z-032f26a7/database.dump`
- After this repair merges, resume the governed release from `duty-upgrade`.

