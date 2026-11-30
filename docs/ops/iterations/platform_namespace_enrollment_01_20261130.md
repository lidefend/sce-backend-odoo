# Platform Namespace Enrollment 01

## Batch identity

- Goal: `PLATFORM-NAMESPACE-ENROLLMENT-01-20261130`
- Branch: `release/deployment-architecture-01-20261130`
- Baseline: `cf9826f674794130c6f218fe6148e1f0df570b02`
- Formal Product Layer: P0 platform kernel product with P4 isolated rehearsal
- Layer Target: `sc.platform.namespace` controlled registration and activation
- Reason: prove namespace identity can be enrolled and read back before live routing
- Why not elsewhere: namespace identity is control-plane data; the gateway only consumes its projection
- Blast radius: platform namespace model, controlled shell entry and disposable rehearsal; no production

## Database policy preflight

```text
TARGET_DATABASE_ROLE=platform_control_rehearsal + isolated_tenant_rehearsal
TARGET_TENANT_ID=lifecycle-rehearsal-only
TARGET_ENVIRONMENT_ID=sc-platform-db-rehearsal
IS_PLATFORM_CONTROL_DATABASE=true
IS_INDUSTRY_CATALOG_DATABASE=false
IS_CUSTOMER_TENANT_DATABASE=false
IS_ISOLATED_REHEARSAL_DATABASE=true
CUSTOMER_BUSINESS_DATA_ALLOWED=false
FIXTURE_ALLOWED=false
EXACT_DATABASE_FILTER_CONFIRMED=true
FILESTORE_IDENTITY_CONFIRMED=true
```

## State boundaries

- Batch: isolated rehearsal and local source validation passed; remote integration pending
- Mainline: not integrated
- Deployment: no persistent environment changed
- User acceptance: not applicable

## Verification responsibility

| Gate | State | Target / evidence | Reason |
| --- | --- | --- | --- |
| Exact identity | required / passed | branch and dirty scope bound to `cf9826f674794130c6f218fe6148e1f0df570b02` | Local batch identity is explicit but not a frozen release candidate |
| Focused changed behavior | required / passed | namespace register, lifecycle rehearsal and retained evidence targets | Non-zero tests and readback cover registration, activation and failure boundaries |
| Existing affected families | required / passed | 5 register, 12 rehearsal and 4 evidence tests | The changed control-plane surface retains its affected test families |
| Owning module baseline | required / deferred_remote | exact-head remote integration | Local planner classifies this as a control-plane change with no backend runtime DB lane; exact-head CI retains full integration responsibility |
| Deployment architecture/documentation | required / passed | `verify.deployment.architecture.contract`, `verify.docs.links` | The gap status and architecture facts remain internally consistent |
| Frontend lint/type/build/browser | excluded | no frontend source or user-visible flow changed | Frontend consumes a later route projection, which is not deployed in this batch |
| Production deployment / user acceptance | excluded | no target-environment authorization | The rehearsal used a disposable database and must not be treated as deployment acceptance |

## Results

- `platform.database.rehearsal.exercise`: PASS
- Namespace `register`: `declared`
- Namespace `activate`: `active`
- `platform.database.rehearsal.readback`: PASS
- Retained evidence: `.runtime/platform-database-rehearsal/evidence/platform-namespace-readback.json`
- Cleanup: isolated containers, network and three volumes removed
- `verify.platform.namespace.enrollment.evidence`: PASS, 4 tests
- `make verify.ci.path_ownership.unit verify.ci.workflow.contract`: PASS
- `make verify.platform.namespace.register.unit verify.platform.database.rehearsal.unit verify.platform.namespace.enrollment.evidence`: PASS, 21 tests
- `make ci.local.iteration`: PASS, 9 selected targets and 131 tests
- `make verify.deployment.architecture.contract verify.docs.links`: PASS, 18 tests

PR #1080 was published for `856f0a0ba36a8d6a286ce100b9886b08ba34b41c`.
Its first exact-head run failed `public_guard` in
`tenant_product_payload_boundary_guard`: an earlier deployment handoff record
contained a fixed customer database and namespace identifier.
`merge_policy_gate/wait_for_fact_checks` failed only because that fact workflow
failed. This is a repository-publication boundary defect, not a namespace,
database or runtime behavior defect.

The handoff record now uses `sc_tenant_<tenant_code>_dev` and describes the
tenant-specific ports and absent tenant namespace without recording customer
identity. The affected guard passes, and the complete
`clean_product_release_scan` passes 14/14 checks.

The subsequent exact-head run passed `public_guard` and the implementation
suites but failed `professional_quality_checks` because the path registry sent
the retained-evidence target into the remote tool-check lane. That target
correctly fail-closes when `.runtime/platform-database-rehearsal/evidence` is
absent from a clean CI checkout.

The verification surface is now split:

- `verify.platform.namespace.enrollment.evidence.unit` is the remote-safe,
  non-zero evidence-contract test.
- `verify.platform.namespace.enrollment.evidence` depends on the unit target and
  additionally reads the local retained rehearsal artifacts.
- Path ownership registers only the unit target in `tool_checks`; the retained
  evidence target is a `local_runtime_check`.

This preserves the fail-closed readback assertion locally and prevents a clean
CI checkout from pretending the disposable environment still exists.

The split-lane fix passes 29 path-ownership tests, the 4-test evidence unit
contract, the retained active readback and the complete local incremental
iteration.

## Mainline resynchronization

While PR #1080 was under exact-head validation, GitHub main advanced from
`e655325ec785f5987026c169194073ff9dfe699e` to
`1567b0aa20eec933347fd1365f554319aefa0522`. The previous PR checks were bound
to the stale base and were not reused.

The governed `workspace.branch.sync-github-published` entry appended main without
rewriting the published branch. The resulting merge commit is
`6839ebe682bf37a85f2fa8e3ff65ebc385315e6a`, with parents
`5923044eb87704500470d0fba2b922f93a03fc78` and
`1567b0aa20eec933347fd1365f554319aefa0522`.

Only the registered generated reports `complexity_budget_report.md` and
`split_plan_queue.md` conflicted. `make ci.delivery.freeze.prepare` passed and
produced no residual tracked changes, so the merged report content already
matches the new-tree generators.

Recovery bundle:

```text
/home/lidefend/workspace/sce-backend-odoo/.git/codex/recovery/published-sync-5923044eb87704500470d0fba2b922f93a03fc78-1567b0aa20eec933347fd1365f554319aefa0522.bundle
sha256=1c20a1e6f2d05f0bf22a79f39c41f87382846c4167f06dceb92851b3ec5d6dac
```

The active run baseline now records the new main. Local affected validation must
pass on a clean descendant, the new head must be pushed to PR #1080, and all
required remote checks must run again from zero.

Independent review then found a merge-blocking P4 contract mismatch: the actual
`sc.platform.namespace.deployment_projection()` includes `tenant_key`, while the
route composer required a namespace field set without it. The previous tests
used a hand-written projection that matched the composer instead of the producer.

The composer now consumes the produced field set and requires the active tenant's
`tenant_key` to equal its `tenant_id` upstream binding. Platform-control
namespaces are forbidden from carrying a tenant key. Regression tests cover a
real seven-field projection, missing/mismatched tenant identity and a platform
row carrying tenant identity.

The initial local iteration selected `verify.daily.permission_truth.capability.orm`
only because the new Make declarations were temporarily placed in
`make/dev_test.mk`, which the path registry correctly classifies as
`backend_runtime`. Moving the declarations to the existing rehearsal section in
`make/dev.mk` leaves `backend_runtime_changed=false`; the rerun selected only the
governance and namespace targets above and passed without the unrelated ORM lane.

Original logs and immutable digests:

```text
.runtime/agent-runs/PLATFORM-NAMESPACE-ENROLLMENT-01-20261130/ci.local.iteration.log
sha256=b3c8adf10e9241abb5c50b36ab364f8879953ace0b5f9f838838f1521af3b258

.runtime/agent-runs/PLATFORM-NAMESPACE-ENROLLMENT-01-20261130/focused-namespace-validation.log
sha256=f698e7bfddd300aa4e35268bcccf28f2440e78f69d63c53b29e72d0867a5915e

.runtime/agent-runs/PLATFORM-NAMESPACE-ENROLLMENT-01-20261130/deployment-contract-and-docs.log
sha256=06be258b4343f280d3c04503434b8c8255277b04dd4577fd71bf351f512c2d6a

.runtime/platform-database-rehearsal/evidence/platform-namespace-readback.json
sha256=a1323c796f2661130b4eb45588fbc454cb181e78a41b2049557c8f7f308ad55c

.runtime/platform-database-rehearsal/evidence/acceptance-ab5362ed44bd49aa8100bfd68ce37998.json
sha256=08655dde3671817adb960763f40aed43b261dd8d56e668296dd747bc41db7f6b
```

The readback records:

```text
namespace_id=ns_000000000101
alias=lifecycle-rehearsal
tenant_key=lifecycle-rehearsal-only
duty_key=tenant_lifecycle_rehearsal
lifecycle_state=active
database_bound=true
customer_business_data_allowed=false
```

## Next exact step

Publish the committed candidate to an exact-head PR and pass the required remote
integration checks. Apply the same controlled registration to the selected formal
tenant only after separate target-environment authorization and database identity
preflight.
