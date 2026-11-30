# Native Operation Execution Boundary v1

## Decision

Generic execution is a closed P0 platform surface. Public intent names remain
compatible, but generic mutations must execute through one
`NativeOperationProxy`.

Public intent identity is an operation or capability identity, never a concrete
Odoo model identity. The target model is carried in request parameters and the
runtime action/contract, then authorized against that model at execution time.

The closed generic execution set is:

- `api.data.create`
- `api.data.write` (alias of `api.data.create`)
- `api.data.unlink`
- `api.data.batch`
- `api.onchange`
- `execute_button`

Adding another generic execution intent requires an architecture change and a
corresponding boundary-registry update. A new `api.data.*` operation is denied by
default.

Existing model-bound intent names are frozen migration debt in
`scripts/verify/baselines/intent_model_bound_migration_v1.json`. They may only
shrink. New public intents or aliases beginning with a declared Odoo model name
are denied; their model must move into `params.model` and execution must use a
generic operation.

## Responsibility

`NativeOperationProxy` owns execution mechanics only:

- resolve the target model and records;
- map the operation to native access mode;
- call Odoo model ACLs and record rules in the current user environment;
- invoke native `create`, `write` or `unlink`;
- return the native recordset.

It does not own product authorization, business state transitions, field
visibility, company/project semantics or intent admission.

Handlers own request decoding and response construction. They may add bounded
business scope checks before invoking the proxy, but they must not replace native
ACL or record rules.

## Excluded intent classes

- Projection: contract, metadata, navigation and capability projections.
- Configuration: form, menu, approval and business-contract lifecycles.
- Collaboration: message, activity and attachment commands.
- Files: attachment upload/download and retention policies.
- Domain commands: submit, approve, reject, publish, rollback and similar model
  state transitions.
- System operations: scheduled jobs and explicitly governed maintenance tasks.

These are not generic CRUD and must not be folded into `NativeOperationProxy`.

## Enforcement

`make verify.intent.execution_boundary.guard` checks that:

- the generic intent set remains explicit;
- every generic handler executes through `NativeOperationProxy`;
- generic handlers own no model/field allowlist;
- generic source kinds cannot appear under an unregistered intent;
- new `api.data.*` operations fail until explicitly classified;
- new model-bound public intents fail immediately;
- stale model-bound migration entries fail so the debt cannot silently drift;
- intent and alias declarations remain unique.

The guard is part of `verify.platform.security.ready`.
