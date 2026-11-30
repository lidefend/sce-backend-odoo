# Local platform-kernel-only validation

## Identity

- Baseline: `6e975ffdd94cb1ea2b1d6d4ce3ca1c84e47bb9d7`
- Candidate branch: `codex/local-platform-one-shot-validation-20261130`
- Runtime profile: `sc-local-platform`
- Database: `sc_platform_control`
- Filter: `^sc_platform_control$`
- Installed product module: `smart_core`
- Frontend artifact: `frontend/apps/web/dist-platform`

## Failure found

The first rebuild inherited `DB_DATA=sc_local_dev_db_data` from the invoking
Make process. `docker compose --env-file` does not override variables already
present in its process environment, so the platform project attempted to mount
the dev database volume. The platform containers were stopped immediately.
The dev volume remained intact with its database directories present.

## Repair

`local_platform_control.compose()` now removes every key declared by the target
environment file from the child environment before invoking Docker Compose.
The target `.env.local.platform` therefore becomes the only source for database,
volume, port and runtime identity.

The platform frontend now builds before runtime startup and writes the exact
`dist-platform/.build-sha256` value into `FRONTEND_BUILD_SHA256`. The runtime
therefore publishes the custom-frontend artifact it actually serves.

`make verify.local.development_lifecycle.unit` passed with 77 tests.

## Runtime proof

The rebuilt environment reports:

- `smart_core`: installed.
- `smart_construction*`: zero installed modules.
- PostgreSQL app owner: `sc_platform_control_app`.
- Database role attributes: `false|true|true|true|true` (`CREATEDB`,
  `CREATEROLE` and membership inheritance only for the platform-control
  provisioning duty; still no superuser).
- DB container mount: `sc_local_platform_db_data`.
- Odoo container mount: `sc_local_platform_odoo_data`.
- Nginx frontend mount: current-worktree `dist-platform`.
- Platform admin group: `smart_core.group_smart_core_admin`.

The platform administrator logged in through
`http://127.0.0.1:18092/t/platform/login` and landed at
`/t/platform/s/workspace.home`. The session claims identify
`sc_platform_control`, namespace `ns_000000000001` and audience
`platform-admin`.

The page presents platform control duties only. No project, contract, payment,
cost, construction, finance, tender or settlement navigation was present.
Opening `租户登记表` reached `/t/platform/a/92` and rendered the controlled
tenant registry. `app.nav` and `runtime-version` both returned HTTP 200, with
zero console, page or failed-request errors.

The runtime publishes the same SHA-256 as `dist-platform/.build-sha256`, and
its source revision matches the candidate commit used by the final rebuild.
Runtime version also identifies namespace `ns_000000000001` and audience
`platform-admin`. Exact values are recorded in `evidence/summary.json`.

## Native selection metadata defect

Opening the first tenant record initially failed with
`FIELD_DESCRIPTOR_CONDITIONAL_REQUIRED` at
`layoutContract.field.lifecycle_state.occ.025399cbf00c0491.fieldDescriptor`.

This was a P0 model metadata declaration defect, not tenant data and not a
frontend parser rule:

- the Python field object contained all five lifecycle values;
- `ir.model.fields.selection` contained zero rows for that field;
- the same model's `audience` field used list form and contained both rows;
- Odoo 17 `_reflect_selections()` reflects only `selection` values that are
  lists, while `lifecycle_state` used a tuple constant;
- localized `fields_get()` therefore returned an empty selection and the
  backend published a selection descriptor without its required pairs.

The declaration was changed to `list(LIFECYCLE_STATES)`. A registry scan found
additional smart_core tuple selections in activation, tenant-extension and
custom-field models; those were converted to reflected list form as well.

The rule is now enforced twice:

- `make verify.native_selection.reflection.guard` statically rejects tuple
  literals and tuple constants before module installation.
- the `selection_reflection_metadata` ORM test scans installed smart_core
  selections and verifies `lifecycle_state` has five
  `ir.model.fields.selection` rows and a non-empty localized `fields_get()`.

After the smart_core upgrade, the tenant record opened successfully at
`/t/platform/r/sc.platform.namespace/1`, rendered lifecycle `运行中` and audience
`平台管理`, and produced zero browser errors.

The focused ORM target could not start a disposable local.test carrier because
Docker reported that all predefined address pools were fully subnetted. This is
recorded as an environment defect; the live platform registry and browser proof
above passed.

Evidence:

- `.runtime/local-platform-validation/evidence/summary.json`
- `.runtime/local-platform-validation/evidence/platform-admin-after-login.png`
- `.runtime/local-platform-validation/evidence/platform-duty-tenant-registry.png`

## Status

The design target is achieved for the platform-admin login and
platform-kernel-only custom frontend. The environment isolation repair remains
to be published through the normal PR process.

## Platform management contract closure

The platform frontend now completes the tenant lifecycle through the same
Contract V2 action/view chain used by product pages:

- native tenant onboarding wizard;
- native database-create wizard;
- database creation and Odoo initialization;
- tenant-owned database role binding;
- activate, suspend, resume and retire;
- native module-management action in kanban and table modes.

The browser journey used only `/api/v1/intent` and the custom Vue frontend. It
did not open an Odoo `/web` management page.

### Contract defects found and closed

- Wizard actions now declare `target=new`; the transient model remains
  unimplemented until submit, matching native Odoo semantics.
- The wizard contract now projects `interactionMode=wizard`; the frontend keeps
  the footer primary action enabled and executes save-before-run.
- Footer actions carry `presentation.region=footer`, so a wizard primary action
  is distinguishable from cancel/overflow actions without model branches.
- Action-context `default_many2one` values are projected as `[id, displayName]`
  by the fact owner.
- Native action-view order is respected: `ir.actions.act_window(38)` declares
  `kanban,tree,form`, and its default Contract V2 surface is now kanban.
- Contract cache identity includes the native action's default view family.
- Kanban contracts publish `listProfile.preference_policy` and mandatory
  `surfacePolicies` budgets.
- The database-create action is a declared window action and is published as a
  platform contextual action in route authority without becoming a duty row.
- Tenant database ownership is transferred to the tenant-specific
  `<database>_app` role after initialization. The platform-control role is not
  the long-term tenant database owner.

### Runtime readback

The final synthetic tenant `sc_tenant_final_mx36hlvj` reached:

```text
declared
→ provisioned
→ active
→ suspended
→ active
→ retired
```

PostgreSQL readback:

```text
database_owner = sc_tenant_final_mx36hlvj_app
tenant_role    = NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
smart_core     = installed
admin user     = present (zh_CN)
```

The platform module-management action rendered 674 native `ir.module.module`
records in kanban and table modes with search, pagination and view switching.

Evidence:

- `.runtime/local-platform-validation/evidence/tenant-full-lifecycle.json`
- `.runtime/local-platform-validation/evidence/tenant-final-provisioned.png`
- `.runtime/local-platform-validation/evidence/tenant-final-retired.png`
- `.runtime/local-platform-validation/evidence/platform-module-management-working.png`
- `.runtime/local-platform-validation/evidence/platform-module-management-table.png`

## Product and industry module onboarding

The platform-control database and a customer tenant database have different
module responsibilities:

- `sc_platform_control` installs only the platform kernel, `smart_core`;
- a newly created tenant database installs the declared `product` module
  profile from `config/tenant/module_sets.v1.json`;
- the tenant profile includes the construction industry modules and does not
  include demo or acceptance-fixture modules;
- the initial tenant administrator receives the declared business
  configuration administrator group after installation.

The module profile and administrator group are deployment declarations. They
are injected by the local platform control environment and are not embedded in
the Vue frontend or in a native Odoo module.

Runtime proof used tenant `sc_tenant_role_mx3740fx`, created through the
custom Vue tenant wizard:

```text
sc_norm_engine               installed
smart_construction_bootstrap installed
smart_construction_bundle    installed
smart_construction_core      installed
smart_construction_portal    installed
smart_construction_scene     installed
smart_construction_seed      installed
smart_core                   installed
smart_license_core           installed
smart_scene                  installed

database_owner = sc_tenant_role_mx3740fx_app
tenant_role    = NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
admin group    = smart_construction_core.group_sc_cap_business_config_admin
admin closure  = smart_core.group_smart_core_business_config_admin
config menu    = smart_construction_core.menu_sc_business_config_center (active)
```

The tenant administrator therefore has the industry module content and the
business-configuration capability required to start standard product setup.
The platform-only validation stack intentionally does not serve the tenant
database or the tenant business frontend; tenant login must use the tenant
runtime bound to that database once the tenant is deployed.

Evidence:

- `.runtime/local-platform-validation/evidence/tenant-product-module-install.json`
- `.runtime/local-platform-validation/evidence/tenant-product-module-installed.png`
- `.runtime/local-platform-validation/evidence/tenant-admin-group-provisioned.json`
- `.runtime/local-platform-validation/evidence/tenant-admin-group-provisioned.png`

## Remote integration corrections

The first exact-head PR run found two declaration-consistency defects:

- the P0 contract fidelity design still referenced the pre-fix hashes for
  `unified_page_contract_v2_assembler.py` and `ui_contract_v2.py`;
- the shared daily runtime compose stack required the two tenant provisioning
  variables from every duty env, while only the platform-control profile owns
  those values.

The source hashes were refreshed to the reviewed product bytes. The shared
compose stack now declares intentionally empty defaults for the two
platform-control provisioning variables, so unrelated duties neither need nor
silently consume them. The platform-control profile still injects the module
and administrator-group declarations explicitly.

The assembled Contract V2 cache was re-pinned to the reviewed assembler inputs
and advanced from cache version `v157` to `v158`. This prevents a contract
produced by older assembly code from remaining visible after deployment.

Correction evidence:

- `verify.frontend.contract_fidelity.plan.unit`: PASS (`45 tests`).
- `verify.daily.runtime.duty.identity.unit`: PASS (`65 tests`).
- `verify.daily.runtime.database.duty`: PASS (`268 tests`).
- `verify.test.coverage.registry`: PASS (`21 tests`); the new
  `selection_reflection_metadata` group is explicitly dispositioned as
  class-selected ORM coverage.
- `verify.unified_page_contract.v2.assembler`: PASS (`18 tests`).

The remaining backend-impact failure was a validation-tool defect rather than
a permission regression: `test_native_view_permission_projection` used database
sequence ids `action_id=590` and `view_id=1776`. In a clean installation those
ids no longer resolve to the project action/form, so both users projected the
same fallback field set. The test now resolves
`action_sc_project_manage` and `view_project_form_sc_core` by XMLID and then
performs the same restricted-vs-admin field assertion.

## Current validation status

- Backend platform duty and capability catalog tests: PASS (`42 tests`).
- Node validation and unified page contract boundaries: PASS (`280 tests`).
- Frontend canonical form presenter: PASS.
- Frontend contract header/action presentation: PASS.
- Local development lifecycle gate: PASS (`77 tests`).
- Native selection reflection guards: PASS (`5 tests`).
- Incremental path routing: PASS (`311 tests`).
- CI path ownership registry: PASS (`29 tests`).
- P0 contract fidelity plan: PASS (`45 tests`).
- Daily runtime duty identity and database-duty surface: PASS (`333 tests`).
- Test coverage registry: PASS (`21 tests`).
- Unified page contract assembler and cache pin: PASS (`18 tests`).
- Platform runtime and browser user journeys: PASS.
- ORM integration carrier: `not_run + environment_defect`; Docker could not
  create `sc-local-test-0b1290501e7a_default` because all predefined address
  pools are fully subnetted. Exact-head remote CI remains responsible for the
  affected ORM and module-baseline coverage.
- Exact-head remote PR checks: pending publication.
