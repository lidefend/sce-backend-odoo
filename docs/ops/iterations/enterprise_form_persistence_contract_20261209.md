# Enterprise Form Persistence Contract 01

## Batch boundary

- Goal: `ENTERPRISE-FORM-PERSISTENCE-CONTRACT-01`
- Branch: `fix/form-page-auth-effective-profile-20261209`
- Baseline: `6c420ca31a0dcda09d7cf9ea12ffc23feb50ae54`
- Formal Product Layer: P0
- Layer Target: Contract V2 effective form profile and persistence action projection
- Module: `smart_core`

The batch fixes the shared form-capability reconciler. It does not special-case
enterprise initialization in the frontend or industry module.

## Product finding

The practice business configuration administrator could open the real Enterprise
Initialization menu, but the page stopped with:

```text
可编辑表单未声明保存动作
actionContract.actionRuleList[actionId=form.save]
P0:smart_core:form_persistence_action
```

The live contract exposed contradictory facts:

- native form `res.company.sc.enterprise.initialization` declares
  `create="0" edit="0"`;
- action context declares `create=false`;
- `effectiveRecordCapabilities.create=false` and `.write=false`;
- yet `effectiveRenderProfile=create`;
- the form has zero body slots and is a native action-button launcher.

The cause is not the Enterprise Initialization page. The shared profile resolver
selected `create` from model ACL alone while the effective capability reconciler
already knew that the native view and entry context denied creation. Any
record-free, non-creatable native form could inherit the same contradictory
profile and trigger the same missing `form.save` gap.

## Repair

- `contract_governance_form_render` now reconciles the render profile against the
  effective capability verdict.
- A requested `create` profile becomes `readonly` only when the native view or
  entry context explicitly denies creation.
- A create ACL denial on a create-capable view remains an explicit page denial
  instead of being silently converted to readonly.
- The handler consumes the reconciled profile immediately, so create-only
  defaults and assembly paths do not continue from a stale profile.
- The assembled contract cache version and input digest are repinned.

## Baseline blocker found during affected validation

`verify.sc_data_scope.rule_coverage` also failed on the clean baseline because
`sc.business.role.capability.group` declares `company_id` without a declaration
entry. The native global rule
`rule_sc_business_role_capability_group_company` already establishes the company
ceiling. The only repair is to register that existing rule as `source_bounded`;
 no ACL or record-rule behavior changes.

The form-render architecture guard still encoded the previous expectation that
a native view denying creation must retain `create`. It now separates native
view denial and action-context denial (`readonly`) from ACL-only denial
(`create` retained for an explicit page denial), matching the shared reconciler.

The relation-entry architecture guard still searched retired business-category
code literals. It now checks the current funding, handling and contract-direction
facts and exercises refund, deduction, incoming and outgoing contract policies.

## Verification

- `make verify.unified_page_contract.v2.runtime`: passed, 165 tests.
- `make verify.unified_page_contract.v2.assembler`: passed, 57 tests.
- `make verify.p0_contract_producer.p0a.descriptor_conformance`: passed, 5
  real ORM tests, including the Enterprise Initialization Action/View path.
- `make verify.contract.architecture.suite`: passed.
- `make verify.sc_data_scope.rule_coverage`: passed, 38 tests.
- `make verify.layout.vocabulary.lint`: passed, 11 tests.
- `make ci.local.iteration`: passed all affected targets, resuming the 37-target
  receipt and executing the 3 pitfall-registry targets; final receipt
  `.runtime/frontend-dev-validation/executions/20261209T000014Z-1046717-563678916/receipt.json`.

The two reusable historical patterns are registered as `PIT-125` (record-free
form profile must reconcile native view and context create denials) and
`PIT-126` (new company-scoped relation models must register their existing
global company rule in the data-scope declaration).

Publishing preflight also found the PIT-113 recurrence in the remote backend
planner: the changed form-profile producer and generated scoped-model carrier
were not owned by an exact independent audit. The weights now map their existing
real ORM tests, so the planner can select the focused coverage instead of failing
with `precise_validation_mapping_required`.

## Daily runtime product acceptance finding

The exact main was merged and deployed successfully as `1.0.0-rc.87`. The
enterprise initialization request returned a successful `ui.contract.v2` with
`pageVisible=true`, a readonly `res.company` form, and all five native launch
buttons. The browser then redirected to
`/workbench?reason=CAPABILITY_MISSING&action_id=966` because ActionView load
preflight re-evaluated stale action-meta `required_capabilities` after the
backend contract had already authorized the page.

This was a second frontend authorization authority, recorded as `PIT-127`.
ActionView now consumes the contract status/access policy and no longer performs
its own menu/action capability gate. Entry authorization remains backend-owned.

The real ORM regression asserts:

- `effectiveRenderProfile=readonly`;
- page remains visible with `pageAuth=read`;
- create/write capabilities remain false;
- native action buttons remain projected;
- no `form.save` action is fabricated.

## Follow-up contract finding

The first exact-main deployment after the frontend authority repair still stopped
at `CAPABILITY_MISSING`. The served Contract V2 was internally contradictory:
`effectiveRenderProfile=readonly` and `effectiveRecordCapabilities.create=false`,
but `sourceContext` recomputed `pageAuth` from the original `create` profile.
The ACL therefore converted an already-readonly page to `pageAuth=none`.

The shared assembler must derive `pageAuth` from the reconciled effective
profile. Explicit create denial on a create-capable form remains a fail-closed
page denial; native view/context denial on a readonly launcher remains a readable
page with its native actions intact.

Repair and verification:

- source-context `pageAuth` now consumes `effective_render_profile`;
- the synthetic matrix proves requested create plus native view/context denial
  publishes `readonly`, `pageAuth=read`, remains visible and has no `form.save`;
- the ACL-only create-denial matrix still publishes `pageAuth=none`,
  `pageVisible=false` and `FORM_CREATE_NOT_ALLOWED`;
- the real Enterprise Initialization ORM regression requires the same readable
  readonly contract with all native launcher actions;
- `make verify.unified_page_contract.v2.runtime`: passed, 166 tests;
- `make verify.unified_page_contract.v2.assembler`: passed, 44 tests;
- `make verify.p0_contract_producer.p0a.descriptor_conformance`: passed, 5 real
  ORM tests;
- `make ci.local.iteration`: passed all 29 affected targets,
  receipt `.runtime/frontend-dev-validation/executions/20261209T014211Z-1968797-969054206/receipt.json`;
- the assembled-contract cache moved to `v212` and was repinned together with its
  input digest;
- the recurrence is recorded as `PIT-128`.

## Rollback

Revert the P0 capability/profile reconciliation, cache pin and focused tests.
No data migration, ACL, record rule or persistent database write is part of this
batch.
