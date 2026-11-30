# Native Operation Execution Boundary v1

## Decision

Generic execution is a closed P0 platform surface. Public intent names remain
compatible, but generic mutations must execute through one
`NativeOperationProxy`.

Public intent identity is an operation or capability identity, never a concrete
Odoo model identity. The target model is carried in request parameters and the
runtime action/contract, then authorized against that model at execution time.

The closed generic execution set is:

- `api.data` (`op=create` / `op=write`; read operations retain their projection path)
- `api.data.create`
- `api.data.write` (alias of `api.data.create`)
- `api.data.unlink`
- `api.data.batch`
- `api.onchange`
- `execute_button`

Adding another generic execution intent requires an architecture change and a
corresponding boundary-registry update. A new `api.data.*` operation is denied by
default.

The twelve model-bound public intents are retired. Their registrations, aliases,
handler dispatch and compatibility budget are removed. New public intents or
aliases beginning with a declared Odoo model name are denied. Business capabilities
remain in native model methods, called through `execute_button` with a fresh
`ui.contract.v2` action identity. There is no migration allowance.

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
- model-bound public intent budget is unconditionally zero;
- intent and alias declarations remain unique.

The multipurpose `api.data` handler is a public mutation entry used by the web
client, not a read-only exception. Its initial create, retry create and write
must use `NativeOperationProxy`; direct ORM mutation calls in those methods are
rejected by the AST guard. This converges native execution, not the public
request/response envelopes: `api.data.create/write` retain their independently
declared idempotency envelope. Payment lifecycle methods are reused directly;
settlement search/preview/introduction and BOQ quantity editing are model-owned
operations under the same native action executor. BOQ baseline checks, idempotency,
amount recomputation and audit remain domain-owned.

The guard is part of `verify.platform.security.ready`.

### Intent authorization execution ownership

`BaseIntentHandler.run()` owns the intent-group decision for each execution in
the effective dispatch environment. Request permission middleware retains
identity, credential scope, navigation and native model/record checks; it does
not repeat the handler-group decision. Handlers implement `handle()` and inherit
`run()`, including execute_button, load_metadata, load_view and meta.describe.
The execution boundary guard rejects declared intent handlers overriding run.
Group decisions are never cached or accepted from caller payload/context; each
execution evaluates current authority. Native ORM and business invariants remain
mandatory at the mutation boundary.
