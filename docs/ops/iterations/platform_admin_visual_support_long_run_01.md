# PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01

## Frozen scope

- Baseline: `1aa7df528186d82749675a38674921c41ac5f8e8`
- Branch: `feature/platform-admin-visual-support-long-run-01`
- Formal product layer: P0 platform kernel, with P1 objects consumed through
  existing authority and P4 used only for governed verification/runtime evidence.
- Current phase: `PAVS-00`, read-only inventory.

The product result is a platform administrator who can complete permitted daily
platform duties through the custom frontend without a developer, using
authoritative data and readback. Platform support is limited to explicitly
authorized read-only diagnostics. Enterprise configuration administration remains
a separate domain and must not require or imply entry into the platform-control
instance.

## Long-task plan

### PAVS-00 - Baseline and capability-to-entry inventory

For each of the seven duties, map:

`platform_duty -> capability -> route/action XMLID -> model -> view -> ACL -> frontend consumer -> runtime result`

Classify every chain as `implemented`, `unverified`, or `real_gap`. This phase is
read-only and may not modify product code, database, permissions, deployment or
credentials.

### PAVS-01 - Real platform-control acceptance

Bind the real platform-control instance and prove:

- platform identity and `system.init` duty projection;
- all seven positive entry paths;
- allowed native and professional management operations;
- read after write;
- tenant/plain-user denial;
- support diagnostics only where an explicit authorization contract exists.

### PAVS-02 - Reproduce, then repair

Only gaps confirmed by PAVS-00 or PAVS-01 are repaired. Existing Odoo CRUD,
professional Vue pages and the single platform authorization authority are reused.

### PAVS-03 - Four-layer integration

Prove one real object across:

1. P0 declaration and platform identity;
2. Odoo XMLID, action, model, view and ACL;
3. Vue consumption and readback;
4. runtime database, namespace, routing and deployment identity.

### PAVS-04 - Unified product acceptance

Run one consolidated platform-administrator journey and publish a seven-duty
acceptance report. Batch acceptance, mainline integration, deployment and user
acceptance remain separate statuses.

## Boundaries

- No generic platform-layer switch/configurator.
- No P4 environment configuration in ordinary platform business UI.
- No second permission system or ACL redesign.
- No artificial writes for read-only duties.
- No support-account implementation without an explicit P0 identity contract.
- No enterprise frontend list/form work in this task.

## PAVS-00 plan and identity (2026-11-29)

1. Resolve the existing run and inspect P0 identity/duty authority and the merged
   platform/industry separation; do not repeat its implementation.
2. Trace all seven declarations through native action/model/view/ACL and Vue
   consumers; distinguish source facts from runtime observations.
3. Record read/write/readback boundaries, denied identities and P4 identity risks.
4. Validate the audit metadata and relevant offline declarations; commit only this
   record and the same run, then wait for review. Do not start PAVS-01.

Source HEAD: `a6139d4956623d58f7c2dce668f51547d136137f`, initially clean.
Its parent is the requested baseline `1aa7df528186d82749675a38674921c41ac5f8e8`
(PR #1059, platform/industry capability separation). The intervening registration
commit changes only the goal, run, active-run binding and this record. Product
source at the audit HEAD therefore equals the requested baseline.

Formal Product Layer: P0; Layer Target: seven-duty authority audit; Module:
`smart_core`, read-only P1 separation and frontend consumers. Standard vs
User-Specific: platform standard. P4 owns only verification and this evidence.
Why Here / Why Not Elsewhere: reuse P0 declarations rather than inventing P1 or
frontend permissions. Blast Radius: two audit/metadata files only. No product,
DB, permission, credential, service, fixture, deployment or remote mutation.
The existing worker worktree and offline run are reused; no new worktree/profile,
port, volume or credential authority is created. Existing other worktrees are
untouched. No live target identity is asserted or borrowed from local.dev/demo.

| Responsibility / gate | State before checks | Entry and identity / reason |
| --- | --- | --- |
| local_targeted / L0 | required | preflight, `make agent.run.resume`, exact source HEAD above + two-file dirty scope |
| local_targeted / L1 | required | `make ci.local.iteration`, `make verify.agent.ledger.unit`, diff/JSON checks, same HEAD/dirty scope |
| local_targeted / offline duty assertions | required | `make verify.platform.duty.contract.unit`; source assertions and pure consumers only |
| owning-module baseline / ORM L2 | excluded | no model, behavior, ACL or test code changes; no module suite required for audit metadata |
| contract/schema production and frontend lint/build | excluded | declarations and consumers inspected, unchanged; no product implementation |
| L3/L4 runtime/browser, upgrade, fixtures | excluded | real platform binding and behavior acceptance reserved for PAVS-01; first phase read-only inventory |
| remote_integration / L5 | excluded | no PR publication/merge requested in PAVS-00; future exact PR HEAD/current base gates remain mandatory |
| scheduled_release | excluded | no current-main release qualification or deployment requested |
| Quick/freeze/product acceptance | excluded | local audit deliverable, not a frozen product release |

## Reused separation and platform identity

`docs/ops/iterations/platform_capability_separation_01.md` documents PR #1059.
Current source confirms P0 `core/platform_capability_catalog.py` and
`handlers/platform_capability_catalog.py` derive capabilities solely from
`core/platform_duty_contract.py`. P1
`services/industry_product_configuration_capability.py` and its industry manifest
keep industry audiences, not platform/support identities. This is reuse of merged
source, not reuse of historical CI as current runtime proof.

Platform entry: `/platform-admin/login`, `/platform-admin` -> `/` with the platform
entry query; `/platform` is an additional guarded duty page. See
`frontend/apps/web/src/router/index.ts:313`, `HomeView.vue:24`, and
`components/platform-duty/PlatformDutyPanel.vue`. The latter consumes
`session.user.platform_duty`; `dutyAction.ts` accepts declared SPA routes and never
uses an API URL as a page. Four XMLIDs resolve through
`core/system_init_identity_payload.py:_duty_action_routes` into `/a/<actual-id>`;
`core/platform_duty_contract.py:build_platform_duty_route_authority_entries`
adds ADMIN_ROUTE authority with `allowed_operation=read`. IDs are runtime facts,
not hardcoded numbers in this audit.

The common platform identity gate is
`addons/smart_core/security/platform_admin.py:platform_control_scope`: current
`smart_core.group_smart_core_admin` membership AND the declared control database
AND `platform-admin` audience. Database declaration precedence is config parameter
`sc.platform.control_db`, environment `SC_PLATFORM_CONTROL_DB`, then governance
constant `sc_platform_control`. Namespace resolution must succeed; group alone,
plain identity, tenant-config identity, break-glass alone, wrong/unresolved audience
are not a platform-control identity. Startup identity and ops controllers use this
shared authority. The Vue guard is a consumer, not an independent authorization.
Native ACL group membership alone does not prove the triple gate on direct RPC.

## Seven-duty capability-to-entry matrix

Paths below are repository-relative. Native XMLIDs have prefix `smart_core.`;
all four native duty actions and listed views live in
`addons/smart_core/views/platform_company_access_views.xml`, loaded by
`addons/smart_core/__manifest__.py:31`. ACL tuples are read/write/create/unlink
from `addons/smart_core/security/ir.model.access.csv`, not runtime observations.
`implemented` requires the complete observed chain; `unverified` means source
exists but live behavior is unproven; `real_gap` identifies a concrete source
contradiction. A gap classification does not claim a reproduced live exploit.

| platform_duty | capability | route / action XMLID | model / authority | view | ACL / authorization | frontend consumer | runtime result / classification |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 平台首页 `platform.home` | `platform.home.open` | `/`, `workspace.home`; no window action | `res.users`/namespace identity -> `SystemInitIdentityPayload` and duty contract; no dedicated CRUD model | no native form; duty projection | common triple gate; no separate duty CRUD ACL | `HomeView.vue` -> `PlatformDutyPanel.vue`; `PlatformDutyView.vue` at `/platform` | not_run, no bound real control instance; **unverified** |
| 租户登记表 `platform.tenant_registry` | `platform.tenant_registry.read` | `smart_core.action_sc_platform_namespace` -> `/a/<id>` | `sc.platform.namespace`, `.alias`; internal link to `sc.platform.database.registration` | `view_sc_platform_namespace_tree`, `_form`; create/edit/delete=0 | admin 1000 for namespace/alias; security-admin 1111 separately; action admin group | duty panel -> `ActionViewShell.vue` -> `ActionView.vue` / native contract form | not_run; **unverified** |
| 维护访问 `platform.maintenance_access` | `platform.maintenance_access.read` | `smart_core.action_sc_platform_maintenance_access` -> `/a/<id>` | `sc.platform.maintenance.access` in `models/platform_database_registry.py` | `view_sc_platform_maintenance_access_tree`, `_form`; create/edit/delete=0 | admin and security-admin 1000; model write/unlink reject direct mutation; governed state-machine authority is separate | duty panel -> shared native action/form consumer | not_run; **unverified** |
| 运维任务 `platform.job_status` | `platform.job_status.read` | `smart_core.action_sc_ops_job` -> `/a/<id>` | `sc.ops.job` in `models/subscription.py:351` | `view_sc_ops_job_tree`, `_form`, no readonly operation attributes | admin 1111, base.group_user 1000; action admin group | duty panel -> shared native action/form consumer; GET ops API is not the page | not_run; **real_gap G-01**, readonly duty versus editable native declaration |
| 平台能力浏览器 `platform.capability_explorer` | `platform.capability_explorer.read` | `/admin/capability-explorer`; `platform.capability.explorer.list/detail/diagnose` | metadata `ir.ui.menu`, `ir.actions.*`, `ir.model`, `ir.ui.view`, `ir.module.module`, `ir.model.access`, `ir.rule`; scene/release extension facts | professional Vue page, no single CRUD action/view XMLID; native view metadata is inspected | handler allows verified platform OR tenant configuration scope, current_database_only; machine denied, no business-record/write authority | `PlatformCapabilityExplorerView.vue`, `api/platformCapabilityExplorer.ts` strict decoder | not_run; **unverified**; legitimate tenant-local explorer is not platform duty leakage |
| 发布运营 `platform.release_operator` | `platform.release_operator.read` (entry capability) | `/admin/release-operator`; `release.operator.surface` and separately authorized write intents | `sc.product.policy`, `sc.scene.snapshot`, `sc.edition.release.snapshot`, `sc.release.action`; release services | `ReleaseOperatorView.vue`; native `action_sc_product_policy`, `action_sc_scene_snapshot`, `action_sc_edition_release_snapshot`, `action_sc_release_action`, corresponding `view_*_tree/form` | `_ReleaseOperatorBaseHandler._check_permissions` requires triple platform gate; native release models admin ACL, not entry capability alone | strict surface decoder, declared actions, `runWrite` -> returned surface or `loadSurface` | not_run; **unverified**; no freeze/promote/approve/rollback executed |
| 订阅实例 `platform.subscription` | `platform.subscription.write` | `smart_core.action_sc_subscription` -> `/a/<id>` | `sc.subscription` -> `sc.subscription.plan`, `res.company`; entitlement is derived separately | `view_sc_subscription_tree`, `_form` | admin 1111, base.group_user 1000; action admin group; ops set endpoint has triple gate | duty panel -> shared native action/form consumer, not a dedicated subscription Vue editor | not_run; **unverified**; native write and authoritative reload not observed |

Counts: implemented 0, unverified 6, real_gap 1. This counts complete end-to-end
chains, not the amount of existing implementation. All seven source entry chains
exist; runtime state remains unknown for all seven.

## Per-duty authority, readback, negative cases and identity risk

| Duty | Authoritative reads / permitted writes / readback | Unauthorized negative and P4 consistency risk |
| --- | --- | --- |
| 平台首页 | Read `system.init` user duty, capabilities and default landing; no write required. Refresh must resolve the same namespace/audience and seven declared keys. | tenant/plain/break-glass-only must not acquire platform duties; wrong entry/header/token namespace must fail. Risk: frontend served entry points to a different DB/audience than backend declaration. |
| 租户登记表 | Read namespace/alias/lifecycle; no platform-admin edit required. Ops tenants GET joins registration and optional tenant-company billing mapping; a company is not a tenant. Compare refresh/native record with same namespace and registration; physical DB stays internal. | direct action/RPC and ops API must not leak platform data to tenant/plain identities; security-admin registry authority is separate. Risk: namespace database_name/duty_key and registry db_name/tenant_key drift, aliases resolving to another carrier. |
| 维护访问 | Read authorization scope, approval, validity and state. No artificial approve/revoke write in this duty. State-machine APIs and independent approver are separate; `grants_business_data_scope` remains false. Readback compares access ID, registration, validity and decision. | plain ledger read, self-approval, expired/revoked grant and direct write/unlink denied. Risk: grant references wrong registration/target or stale validity; maintenance authorization never implies customer business data access. |
| 运维任务 | Read `sc.ops.job` status/timestamps/result/error; GET `/api/ops/job/status` reads the same records after platform gate. No task creation/status editing needed for read duty. Reload by same ID/trace must match producer evidence. | tenant/plain ops API denied; native base-user read ACL needs distinct record-scope verification, not an assumed global denial. Risk: platform-local rows do not automatically represent remote P4 worker jobs, and no declaration proves cross-carrier aggregation. G-01 below. |
| 平台能力浏览器 | Read actual current-DB installed/native metadata and diagnosis/token; no explorer CRUD. Catalog-entry management action, when declared, delegates to separately authorized release write intent and is not diagnostic write authority. Re-read same native identity/catalog token and stale-token errors. | plain/machine denied; tenant config may read its own DB explorer but gets no platform duties or cross-DB access. Risk: installed modules/native IDs/catalog token are carrier-specific and cannot be borrowed from demo or another namespace. |
| 发布运营 | `release.operator.surface` is read model; freeze/promote/approve/rollback and policy/catalog changes proxy model/services. Handler rebuilds surface; some writes also return explicit readback; Vue `runWrite` consumes returned surface or re-fetches. Read entry key alone is not write authorization. | tenant config/plain/wrong audience must be denied; snapshot/action/product identity and state transitions also need negative runtime cases. Risk: release snapshot/active policy IDs must belong to the same control carrier and product; source SHA is not deployed SHA. |
| 订阅实例 | Native CRUD on subscription; plan/company relations must resolve authoritative objects. POST `/api/ops/subscription/set` creates/updates and returns ID, not full readback; subsequent native read and ops tenant projection must agree on company/plan/state/dates/entitlement. No API call executed here. | tenant/plain ops set denied; direct RPC permission and base-user read scope need verification separately. Risk: `company_id` is DB-local; registration tenant_key -> company mapping must be explicit, not guessed across DBs. |

## Findings and bounded follow-up

**G-01 — real_gap, P0 declaration consistency (not a runtime exploit claim).**
`core/platform_duty_contract.py:55` declares only `platform.job_status.read`, and
its route authority declares read. Yet
`views/platform_company_access_views.xml:336` and `:350` contain editable native
roots, `security/ir.model.access.csv:13` grants platform-admin 1111, and
`models/subscription.py:351` declares editable status/result fields. This differs
from explicit readonly namespace/maintenance views. Existing tests check official
entry routing, not native readonly behavior. Review should decide the owning P0
closure after reproduction; this audit neither changes ACL architecture nor adds
job writes. Actual Vue buttons, RPC outcome and effective record rules remain
unverified until the authorized runtime phase.

**U-01 — real platform target/evidence not bound.** The run is `kind=offline` and
contains no platform runtime readback. `config/ops/daily_runtime_database_duties.v1.json`
declares control DB `sc_platform_control`, app role `sc_platform_control_app`,
exact filter `^sc_platform_control$`, separate maintenance role, filestore/session
namespace and fixed volumes. These are configuration facts, not observations of
an online service. `security/namespace_resolver.py`,
`models/platform_namespace.py:_check_database_declaration` (constraint logic),
and `models/platform_database_registry.py` form the registry chain. Before any
later runtime evidence, compare actual entry routing, namespace, token audience,
configured/control DB, registered tenant/role/duty, filestore/session scope,
served source identity and native XMLID IDs through an existing governed target.
Do not expose these P4 bindings in normal business UI. No production access was
performed. Historical demo observations and October control initialization notes
are not current control-instance evidence.

**U-02 — negative entry denial is not native data isolation proof.** Existing ops
and intent handlers gate platform access, but `base.group_user` has read ACLs on
subscriptions/jobs and platform groups are also used on tenant instances. Do not
claim native record denial from a router guard or invent a second permission
system. PAVS-01 must separately observe API, native action/RPC, record rules and
current identity within its approved target, preserving legitimate tenant-local
capability exploration.

**Support boundary (outside the seven-duty count).**
`data/platform_capability_catalog_v1.json` explicitly marks `support.diagnostics`
planned and states that the support identity contract is not implemented.
`handlers/platform_capability_catalog.py` does not infer support from a group.
This is a known deferred identity prerequisite, not authorization to create a
support account or enable diagnostics. Support remains unavailable until explicit
P0 identity and read-only authority exist.

## Existing tests and evidence limits

- `tests/test_platform_admin_duty_contract.py`: platform/tenant/plain projection,
  break-glass exclusion, official routes, missing action handling, shared
  authorization and frontend duty action tests via the governed Make target.
- `tests/test_platform_capability_catalog.py`: P0-only source and support planned;
  handler allows verified platform and rejects tenant group, tenant config and
  unresolved audience. These verify the merged separation without new product code.
- `tests/test_platform_capability_explorer.py`: current DB/token identity, native
  groups/ACL layers, source authority and diagnosis; no proof of a real carrier.
- `tests/test_platform_database_governance_orm.py` and
  `tests/test_platform_maintenance_access_http.py`: independent approval,
  expiry/revocation, append-only and unrelated-principal denial; inventoried only,
  not executed/reused as current ORM proof.
- `handlers/release_operator.py`, `delivery/release_operator_surface_service.py`
  and `tests/test_release_operator_surface_copy_backend.py` establish source
  read-model/copy coverage; real write/readback and recovery remain PAVS-01 work.

Raw verification results and phase outcome are indexed only in the existing run.
No old runtime receipt is promoted to current platform acceptance.

## PAVS-00 verification and handoff

- `make agent.run.resume`: resolved correct branch/base/run, no out-of-scope paths.
- `make verify.platform.duty.contract.unit`: passed, 27 duty Python tests + 8
  catalog Python tests + 4 frontend action tests = **39**, 0.55 seconds.
  Original log: `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs00-duty.log`.
- `make ci.local.iteration`: passed, 6.60 seconds; one selected target executed,
  `verify.agent.ledger.unit` **18 tests**, plus ledger/static guards. Receipt:
  `.runtime/frontend-dev-validation/executions/20261129T093350Z-277-747474272/receipt.json`.
  Original log: `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs00-iteration.log`.
  This command reported scan planning modes; that is not a completed full public
  scan, PR integration, or runtime result. Existing size advisory is unchanged.
- Final ledger validation and diff/identity checks are indexed in the same run.
  The final documentation correction/result summary changes only metadata; product
  duty inputs remain byte-identical, so those 39 tests are not repeated.
- No required command failed. Shell startup emitted existing `PS1: unbound variable`
  notices; commands reached explicit successful test/guard terminal results.

PAVS-00 audit deliverable is complete for review; overall goal remains in progress.
Batch product acceptance, mainline integration, deployment and target-user acceptance
are **not_run**, not claimed complete. Review is pending; no PAVS-01 work or product
repair is authorized by this handoff. The current source gap is recorded, not fixed.
Only the two owned files are modified; commit is blocked as recorded below. Local raw logs remain in ignored evidence
storage referenced by the run. Before commit, rollback is restoration of these two owned files to the source HEAD; after commit, revert the audit commit. There is
no database or runtime state to restore. Next exact step: review this seven-duty
matrix and G-01/U-01/U-02, then explicitly select the next phase; do not auto-resume
into PAVS-01 or a repair lane.

### Controller sandbox commit limitation and recovery

The background controller worker completed the audit but its systemd sandbox could
not write the linked worktree's common Git metadata:
`Unable to create /home/lidefend/workspace/sce-backend-odoo/.git/worktrees/sce-backend-odoo-agent-worker/index.lock: Read-only file system`.
The worker safely stopped, preserved the two owned audit files, and did not bypass
Git or delete a lock. The interactive governed executor then committed exactly
those two files with the normal pre-commit generated-evidence gate. No product or
runtime mutation occurred.

PAVS-00 was approved by the owner, who authorized continuation into PAVS-01.

## PAVS-01 real platform-control acceptance

The real target was the registered `sc_platform_control` duty on `sc-root`,
reached through a read-only local forward to its loopback listener. Runtime
credentials were read from the existing 0600 duty files; no credential value was
printed, committed or passed as an argv value.

Runtime identity:

- database: `sc_platform_control`
- namespace: `ns_000000000001` / `platform`
- audience: `platform-admin`
- deployed source: `b4cfb53a4c5ac408e416c6f160c0b64e3a6edff2`
- frontend build: `429fa052e4c14236a6fe686caadda9906fe6d2a08e3aed279dca48734425e6ae`

The deployed source is one mainline commit behind the P0/P1 separation merge
`1aa7df52`. The seven-duty contract and pages were observed on the deployed
runtime, but the merged separation source itself is not deployed and is not
claimed as accepted here.

### Positive platform identity and seven entries

`system.init` and `/api/ops/platform-duty` both returned
`trusted_instance_verified=true` with the same seven duties and capabilities:

`platform.home`, `platform.tenant_registry`, `platform.maintenance_access`,
`platform.job_status`, `platform.capability_explorer`,
`platform.release_operator`, `platform.subscription`.

A Playwright session logged in as the real platform administrator and opened all
seven projected routes. Every entry returned HTTP 200, stayed in the authenticated
shell and rendered non-empty main content.

- report: `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/platform-duty-browser-pass/report.json`
- screenshots: `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/platform-duty-browser-pass/`
- log: `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/platform-duty-browser-pass.log`

### Capability explorer and read models

The real capability explorer loaded 57 native entries, rendered summary/detail
facts, recovered from an injected stale catalog token, and passed its desktop and
mobile browser contract.

The same platform token returned:

- `/api/ops/tenants`: 200, one registered tenant.
- `/api/ops/maintenance/access`: 200, five rows; the caller is not security admin.
- `/api/ops/job/status`: 200, zero jobs.
- `release.operator.surface`: 200, `release_operator_surface_v1`,
  `platform.standard`.

Structured readback:
`.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs01-runtime-readback.json`.

### Negative identity

`sc_test_admin` is a real Demo tenant user carrying
`smart_core.group_smart_core_admin`, but on `sc_demo` it is not a platform
administrator. Runtime readback returned:

- `is_platform_admin=false`
- `is_tenant_config_admin=true`
- audience `tenant`
- only the four `tenant.config.*` duties
- tenant token replayed against the platform-control endpoint: HTTP 401

This proves that platform Group membership alone does not manufacture platform
identity across the real tenant boundary.

### Confirmed gap and remaining verification

G-01 is now confirmed visually: the real 运维任务 page displays “新建” and
“批量导入” although the duty declares only `platform.job_status.read`.

Screenshot:
`.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/platform-duty-browser-pass/platform.job_status.png`.

The following remain unverified:

- subscription write/readback because the platform-control database has zero
  subscription rows;
- release freeze/promote/rollback writes because no active candidate or rollback
  target exists;
- acceptance on the merged source `1aa7df52`, because the deployed runtime still
  serves `b4cfb53a`.

PAVS-02 must fix only reproduced gaps. For G-01 the minimal candidate is to make
the native job action/list entry visibly read-only; ACL architecture and the
platform identity system are not in scope.

## PAVS-02 G-01 source repair

The confirmed read-only defect is fixed in the P0 native view declaration:

- `view_sc_ops_job_tree`: `create="0" edit="0" delete="0"`;
- `view_sc_ops_job_form`: `create="0" edit="0" delete="0"`;
- every displayed job field is explicitly readonly.

No ACL row, group, record rule, platform identity rule, route or database value
was changed. The existing platform administrator may therefore retain native
model permissions while the declared read-only duty no longer offers write
controls.

Verification:

- `make verify.platform.duty.contract.unit`: 40 tests passed, including the new
  native-view read-only assertion.
- `make ci.local.iteration`: passed 5 affected targets. The selected platform
  multi-company/data-space ORM lane passed 121 tests; coverage registry passed 21.

Logs and receipt:

- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs02-duty.log`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs02-iteration.log`
- `.runtime/frontend-dev-validation/executions/20261129T101703Z-2384322-982173331/receipt.json`

The deployed platform-control instance still serves `b4cfb53a`, so the browser
recheck of the corrected job page is `not_run` until a governed deployment is
authorized. Source validation does not substitute for that deployment check.

## Platform capability inventory and contract wiring

The owner confirmed that platform visualization exists to remove database and
source inspection from routine administration. The platform must make capability
sources, scenarios, generated contracts and management gaps visible in the product.

The seven existing duty entries are presentation/management instances, not the
architecture taxonomy. Platform responsibilities are grouped into seven domains:

1. tenant and entry lifecycle;
2. platform identity and maintenance authorization;
3. capability, scenario and contract governance;
4. product release and rollback;
5. subscription and license;
6. operations health and diagnosis;
7. security audit and recovery.

Odoo remains the execution authority. Module discovery and installation, database
management, native users/groups/ACL, menus, actions, views and module upgrades are
not rebuilt in this task. Existing `ui.contract` / `ui.contract.v2`,
`release.operator.*`, low-code configuration, scene package and health contracts
remain the contract-generation chain. Platform work is limited to binding installed
module facts into platform scenarios and delivering the resulting existing
contracts to the frontend with action state, confirmation, diagnosis and readback.

Installed modules dynamically contribute capability candidates. In the local
platform-control instance the browser reports:

- 12 installed modules;
- 6 modules with navigable menu/action capabilities;
- 2 action-definition-only modules;
- 4 technical modules without native actions or menus;
- 57 native capability candidates;
- 57 candidates bound to the seven platform responsibility scenarios;
- 0 unbound candidates.

The 57 count is specifically the intersection of leaf menus and supported Actions.
It is not the module count, Action XMLID count, generated contract count or P0 duty
count. The capability browser now shows this definition, per-module XMLID/action
coverage and the seven scenario/contract states directly in the UI.

Evidence:

- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-capability-source-scenarios-final/report.json`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-capability-source-scenarios-final/01-desktop-list.png`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-capability-source-scenarios-final.log`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-native-module-surface/report.json`

The native Apps/module action `base.open_module_tree` is discoverable and bound to
the release lifecycle scenario, but direct navigation from the platform-control
instance returns `NAVIGATION_AUTHORITY_DENIED`. This is an intentional platform
control boundary rather than a missing module-manager implementation: the control
instance installs only its declared platform modules, while industry product modules
belong in tenant databases and are installed through the governed tenant/product
provisioning path.

This establishes the next contract-wiring gap:

- tenant-side native module discovery/installation uses existing Odoo capabilities;
- platform-side product installation must orchestrate the target tenant database
  through P4 and must not install industry modules into platform control;
- database creation/restoration uses Odoo/database-native operations behind P4,
  while platform control stores registration, lifecycle, audit and readback;
- frontend work must consume existing contracts and add only missing operation
  projections and authoritative readback.

## Native tree toolbar action consumption and execution closure

The local persistent platform-control profile (`sc-local-platform`,
`sc_platform_control`, `http://127.0.0.1:18092`) is now the runtime target for
this iteration. The previous sc-root observations remain historical evidence and
are not used as current acceptance.

The native Apps tree declares `button_immediate_install` and
`button_immediate_upgrade` inside `/tree/header`. The contract chain now preserves
all required facts in one path:

- native parser: header buttons remain separate from row buttons;
- V2 action rule: `sourceWidgetId=page.header`,
  `sourceChannel=native_tree_toolbar_action`, `selection=multi`,
  `executionScope=record`, and the native `/tree[1]/header[1]/button[n]`
  occurrence identity;
- frontend: tree-toolbar actions render once in the list leading slot, are
  disabled until a row is selected, and are excluded from the generic quick-action
  projection;
- execute-button request: the declared source channel travels with action,
  backend identity, source widget and execution scope;
- backend execution: source view type and batch execution are separate facts. A
  tree-toolbar record action reloads the tree contract for every selected record,
  while a `recordset` action remains one recordset request;
- platform authorization: `execute_button` keeps its data-operator gate for
  normal business users and opts into the existing
  group + platform-control instance + `platform-admin` audience predicate for
  platform administrators. Odoo model ACL, record rule and fresh contract
  reauthorization remain mandatory.

Obsolete V1 execution paths were removed from the V2 handler. The dead
`_resolve_entry_contract`/`_envelope` compatibility path and its tests were
deleted, and the always-true `native_surface_source` branch was collapsed. The
assembled contract cache was re-pinned to
`ui-contract-v2-demand-driven-snapshot-v137`.

Browser evidence:

- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-capability-source-final4/report.json`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-native-toolbar-consumption-v137/report.json`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/local-platform-native-module-action-final4/report.json`

The final action probe proved:

- platform administrator `execute_button` dry-run returned 200;
- the installed `smart_core` row read back with unchanged state/version;
- a tampered backend identity returned 403;
- an unauthenticated request returned 401;
- `Activate` and `Upgrade` each appeared exactly once, were disabled before row
  selection and enabled after selection.

This closes the native module-action visualization and authorization chain. It
does not authorize installing industry modules into the platform-control
database; tenant product installation remains a governed target-database operation.

Final local affected iteration:

- `make ci.local.iteration`: 62 targets passed;
- receipt:
  `.runtime/frontend-dev-validation/executions/20261129T134532Z-345467-671420783/receipt.json`;
- frontend build fingerprint:
  `9d44524bc903ef2655a2878308ab7d30db50dea182353303008dc8c870198ee6`;
- capability explorer browser: 57 entries, source/module/scenario assertions
  passed, stale-token recovery passed;
- unauthenticated/tampered execute-button requests returned 401/403, while the
  authorized dry run returned 200 with authoritative readback unchanged.

The negative browser identity was explicitly skipped only because the local
platform-control database has no provisioned non-management synthetic login.
Platform duty negative identity and execute-button negative authorization are
covered by the unit/runtime probes above; this limitation is not recorded as a
passing browser-negative case.

Capability source and scenario status labels are now contract facts emitted by
P0 (`status_label`, `contract_status_label`). The frontend no longer maps status
codes to business copy.

## Current native view parsing boundary

The current backend has semantic parsers for ten native page/action view
structures: `tree/list`, `form`, `kanban`, `search`, `pivot`, `graph`,
`calendar`, `gantt`, `hierarchy`, and `activity`. `list` is an alias of `tree`,
not a separate parser.

`dashboard` is declared by configuration and by the V2 layout enum and has a
contract block, but there is no native `_parse_dashboard_view` implementation.
It is therefore a compatibility/declared block, not an accepted native parser.

The lossless DOM parser and occurrence identity are generic across these views;
the semantic adapter remains specific to each structure. Frontend
renderer readiness is separate from parser support: list/table, kanban, pivot,
graph, activity, calendar, and hierarchy are ready; gantt and dashboard fall
back to readable records; form uses the record-form runtime; search is consumed
by the collection toolbar rather than as a standalone page. The current
candidate is replayed onto main after PR #1071, so the calendar renderer and
existing hierarchy browser are inherited as reviewed P1 consumption rather than
duplicated in this platform-management change.

QWeb is also parsed, but as a template contract rather than a page runtime:
template identity, `t-name`, `t-call`, `t-set`, control-flow expressions,
field/button occurrences, node identity, and inheritance are preserved.
QWeb output explicitly declares `executable=false` and
`execution_context_required=true`; template existence alone does not create an
executable page.

Hierarchy was an installed-module gap at the earlier platform branch baseline.
The development database contains hierarchy views on `hr.department`,
`hr.employee` and `hr.employee.public`. PR #1071 now supplies the lossless
parent/child fields, node identities and contract projection, and the frontend
consumes it through the existing hierarchy browser. This platform-management
candidate reuses that merged path.

Exact parser evidence:

- `test_native_view_parser_surfaces.py`: 57 tests passed;
- `test_contract_mixin_view_surfaces.py`: 7 tests passed;
- `make verify.view.orchestration_boundary_guard`: passed;
- actual QWeb `ir_ui_view:90`: 8 nodes, 3 field occurrences, 8 expression
  occurrences, `executable=false`;
- actual hierarchy `ir_ui_view:682`: `parent_id`, `child_ids`,
  template `hierarchy-box`, 15 node occurrences.
- `make ci.local.iteration`: 27 affected targets executed and 39 unchanged
  targets reused with zero failures; receipt
  `.runtime/frontend-dev-validation/executions/20261129T163121Z-2003490-420616509/receipt.json`.

## Remote CI isolation repair

The exact remote candidate `77ea5ad1978581b0776b0da4288fa46079829217`
exposed two test-tool defects without changing product authorization:

- the scene activation loader stub did not provide
  `user_is_platform_control_admin`, which the shared intent authorization module
  now imports;
- a preceding standalone execute-button test left a process-global
  `odoo.tools.safe_eval` stub that returned `{}` for every expression, causing
  later field-context tests to disagree with the same-file result.

The repair is test-only:

- the scene stub declares both current platform identity predicates;
- the V2 boundary fixture discards only module-like test shims for
  `odoo.tools.safe_eval`, preserving a real installed Odoo module.

Exact local evidence:

- scene activation file: 106 tests passed;
- the same nine changed smart_core test files run in one process through the CI
  mixed-python runner: 485 tests passed;
- V2 boundaries file in isolation: 176 tests passed.

## PAVS-04 platform-control visual acceptance

The candidate was replayed onto current main `9a2a477591ebfc0ccb5512ac9c015bf5a0b9aa55`
and the local platform-control runtime was upgraded from the working tree before
acceptance. The registered target remained:

- project: `sc-local-platform`
- database: `sc_platform_control`
- namespace: `ns_000000000001` / `platform`
- audience: `platform-admin`
- entry: `http://127.0.0.1:18092/t/platform/login`
- platform module set: `smart_core` only
- frontend build: `75f7f1b239887e6253758b2b084291a0fa77fcbaf972f3a91d285215edb7f731`

### Seven duties and authoritative read models

`system.init` projected all seven duties, and the platform administrator opened
all seven entries with HTTP 200 and non-empty content:

`platform.home`, `platform.tenant_registry`,
`platform.maintenance_access`, `platform.job_status`,
`platform.capability_explorer`, `platform.release_operator`, and
`platform.subscription`.

Current read-model counts were:

- tenant registry: one registered tenant;
- maintenance access: zero current grants;
- operations jobs: zero jobs;
- capability explorer: 57 native capability candidates bound to all seven
  platform responsibility scenarios;
- subscriptions: zero records after the acceptance fixture was cleaned up.

Evidence:

- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-duty-browser-final/report.json`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-duty-readback-final/report.json`

The operations task page was rechecked on the upgraded runtime. It no longer
shows create or batch-import actions, and the list is read-only. The screenshot
is `pavs04-duty-browser-final/platform.job_status.png`.

### Capability explorer and native action loop

The professional capability browser passed desktop, detail, stale-token
recovery, mobile, and denied-principal cases:

- 57 entries;
- seven declared platform scenarios;
- stale token recovered through the declared reload path;
- a temporary user with only `base.group_user` was redirected from the
  explorer route and denied by the handler;
- the temporary user was deleted and read back as absent.

The native module-action loop also passed:

- authorized dry run HTTP 200;
- installed module readback unchanged;
- tampered backend identity HTTP 403;
- unauthenticated request HTTP 401.

Evidence:

- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-capability-explorer-final/report.json`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-native-module-action/report.json`

### Subscription write and readback

The platform subscription form initially exposed a real authorization defect:
the platform administrator could open the create form but `api.onchange` was
still gated to the business data-operator group. The P0 handlers now declare the
existing `PLATFORM_CONTROL_ADMIN_ALLOWED` opt-in for `api.onchange` and
`api.data.create/write`. This does not bypass Odoo ACL or record rules.

The corrected browser journey then:

1. opened the native subscription view;
2. loaded the form without permission errors;
3. created a synthetic subscription through the frontend;
4. read the row back in the list;
5. authoritatively read the same record through `api.data`;
6. deleted the synthetic record and verified zero remaining.

The authoritative readback matched company, plan, state, dates, trial flag, and
note. Evidence is under
`.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-subscription-create-pass2/`.

### Release operator truthfulness

The platform kernel product intentionally has no business pages. Its release
freeze action is therefore not executable. The previous surface incorrectly
reported the action as enabled even though the freeze service failed with
`RELEASE_PREFLIGHT_BLOCKED:has_product_pages`.

The read model now carries the preflight result into the action:

- `enabled=false`;
- `reason_code=RELEASE_PREFLIGHT_BLOCKED`;
- `blocking_checks=["has_product_pages"]`.

The release page renders the disabled action and preserves the authoritative
`platform.standard` / `v1` release state. Freeze, promote, and rollback were not
executed on a product with no product pages; that is the correct fail-closed
result, not a skipped success.

Evidence:

- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-release-surface-after/report.json`
- `.runtime/agent-runs/PLATFORM-ADMIN-VISUAL-SUPPORT-LONG-RUN-01/pavs04-release-surface-after/release-operator.png`

### PAVS-04 local result

The complete affected local iteration passed:

- receipt:
  `.runtime/frontend-dev-validation/executions/20261130T013918Z-3706831-120967133/receipt.json`
- 70 targets executed;
- 2,143 targeted tests;
- zero blocked, not-run, or unmapped targets.

This closes batch and local platform-control product acceptance. Remote PR
integration, mainline merge, deployment, and acceptance on a deployed release
remain separate statuses and are not implied by this result.

### Current-main rebind and final local validation (2026-11-30)

The candidate was synchronized to current main
`61bfc0e213a2ace413bb61953dc5b62bcc777dc4`. Its last local source head before
this validation repair is
`14347cee152fb94b695cad28dce67759e7244035`.

The affected iteration found one stale test-only call: the authority test still
passed `collection=True` after the handler contract split that keyword into
`source_view_type` and `collection_execution`. The product handler remained
unchanged. Updating the test to `source_view_type="tree"` and
`collection_execution=True` restored the authority test:

- `make verify.execute_button.authority.unit`: 43/43 passed;
- `make ci.local.iteration`: 38 targets executed and 32 reused;
- 1,079 affected tests passed;
- zero blocked, not-run, or unmapped targets;
- receipt:
  `.runtime/frontend-dev-validation/executions/20261130T022709Z-78213-565457840/receipt.json`.

This is still local batch evidence. Exact-head remote checks and mainline
integration remain pending until the corrected candidate is published.

### Native QWeb mainline sync (2026-11-30)

Main advanced from `61bfc0e213a2ace413bb61953dc5b62bcc777dc4` to
`1d2a1acc072f47b4186f0c5fb87bb8685b1b0d6b` by merging PR #1074's native QWeb
semantic contract.

The governed published-branch synchronization first rejected unapproved
generated-report conflicts and restored the original candidate. After a precise
pre-sync reconciliation, it appended exact main and produced merge HEAD
`47ccda1f5616ee46ff3e0e6a52ff7c01ee35f375`. The combined tree now contains both:

- the platform-administration visual and management closeout; and
- native QWeb semantic projection into the same Contract V2 carrier.

The combined assembly inputs require a distinct cache identity:
`ui-contract-v2-demand-driven-snapshot-v154`. Its recomputed input digest is
`05f997347fd575fdc685b0038e25ab13e50912a3cc34ffe3b7b9e31e93a4b9e7`.
`make verify.unified_page_contract.v2.assembler` passed, and
`make ci.delivery.freeze.prepare` regenerated and validated all content-bound
generated evidence on the merged tree.

### Post-sync ORM environment defect (2026-11-30)

The first exact iteration on merge head
`10b03974b1fb220836c0b2e066def2f16dbbb84f` passed 12 executed targets and 189
tests before the worktree-scoped PostgreSQL container failed:

- the container has a 64 MiB `/dev/shm` limit;
- PostgreSQL could not resize a 32 MiB shared-memory segment during a parallel
  query;
- the backend terminated with a segmentation fault and the database entered
  recovery mode;
- all 16 selected ORM setup classes then failed on connection refusal, before
  any product assertion executed.

The receipt is
`.runtime/frontend-dev-validation/executions/20261130T024928Z-338419-604419067/receipt.json`
and the raw database log is
`.runtime/test-baseline/1796007056173303552/odoo.log`.

This is classified as `environment_defect`, not a product pass or failure.
`make local.test.down` and `make local.test.up` preserved the disposable volume
and restarted PostgreSQL. Exact-head remote CI remains the integration gate.

### Final source and mainline closeout

PR #1060 was merged through the protected squash flow after all required checks
passed on exact head
`af1c46b8c6dfc0b69305329f95bd503a87df963b`.

- reviewed base: `1d2a1acc072f47b4186f0c5fb87bb8685b1b0d6b`
- merged source: `af1c46b8c6dfc0b69305329f95bd503a87df963b`
- main merge commit: `b130813855c17252203832ae8b7795d48b680ccd`
- merged at: `2026-11-30T03:20:40Z`
- required checks: all completed successfully
- failed or pending required checks: none

The final source scope is therefore closed. The seven platform duties, platform
and industry capability separation, platform capability scenarios,
professional capability browser, truthful release operator surface, and
authorized platform-control write/readback behavior are integrated in main.

Deployment and deployed target-user acceptance were not executed and remain
separate work. The local main ref was not fast-forwarded because another
worktree currently owns the `main` branch; remote `origin/main` was read back
directly at the merge commit above.
