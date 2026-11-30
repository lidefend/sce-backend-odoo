# Native Create Default Authority

## Identity

- Baseline: `8cb31392be2002433dbaae9e6aa77396b097b2ed`
- Branch: `fix/native-create-default-authority-20261201`
- Layer: P0 generic `api.data` create preparation
- Affected product surface: `sc.business.role`

## Evidence

The daily form contract declared `form.save` with `intent=api.data`,
`operation=create`, `allowed=true` and `requiredRight=create`. The same request
was denied by the handler with `PERMISSION_DENIED`.

Native diagnostics established:

- `the business configuration administrator` has `group_sc_cap_business_config_admin`.
- The model ACL grants create.
- A direct user-scoped `create()` with name, code and company succeeds.
- The handler adds readonly defaults such as `state` and `source_kind`.
- The business role model correctly rejects those system-owned fields.

## Decision

Generic create may merge normal writable defaults, but must not materialize
unsupplied readonly defaults into the caller payload. The native model
`create()` remains the owner of those defaults and of all lifecycle validation.

## Validation

Default boundary: 42 tests passed with the real default merge helper.
The first ORM attempt passed its 51 cases but its candidate receipt failed because
source bytes changed during execution; retained as invalid evidence.
The second stable attempt passed 53 cases, including actual role create and
rejection of explicit system-owned fields. This result predates proxy convergence.

Expanded execution-chain validation is pending: real request permission, Registry
resolution, router, BaseIntentHandler, native proxy, response normalization and
readback. Only the authenticated HTTP carrier is supplied by the test; this is not
a browser/token/HTTP end-to-end claim.

Independent review is excluded by the owner's explicit instruction.

## Unified intent convergence audit and change

The actual web createRecord/writeRecord functions use api.data with an op payload.
Previously this handler called ORM create/write directly and was omitted from the
closed generic-intent guard. api.data.create/write separately used the native proxy.
The initial/retry create and write now use NativeOperationProxy, and api.data is
registered in the guarded surface. AST negative tests reject a direct ORM mutation
even when another call in the same class uses the proxy.

Public envelopes remain distinct: api.data.create/write include an idempotency
protocol; api.data retains the existing form/list envelope. Shared native execution
does not by itself establish complete protocol convergence.

Twelve model-bound public intents remain registered migration debt. Payment action
projection and settlement contract normalizers still produce their names, and the
BOQ patch frontend still consumes its specialized concurrency protocol. Removing
those names requires producer/consumer migration and business regression; none is
reported retired by this change.

Known evidence limitation: the generic guard proves declared call sites, not all
Python control flow. Authenticated ORM request-chain tests complement it. Browser,
namespace/token transport, remote integration and deployment remain separate gates.

## Final default and retry boundary

Model-owned fields are excluded after fallback hooks as well as before default_get.
A NOT NULL retry cannot manufacture a model-owned default either. Explicit caller
values remain subject to the native model's rejection. The real fallback test uses
a readonly user_id with a current-user fallback, ordinary writable defaults,
explicit values and the industry skip hook.

The authenticated request-chain iteration passed all 54 business-role tests before
this final fallback hardening. Final affected iteration and mutation rollback tests
will bind the resulting candidate inputs.

## Dispatcher test collection closure

The combined atomicity/dispatcher selection executed only the 12 atomicity cases.
The existing dispatcher test group was explicitly unwired and its module absent
from smart_core.tests. It is now imported and has a dedicated governed ORM target
and on-demand coverage disposition. That target executed all 4 tests successfully;
no claim is based on the earlier combined-tag success. The final request-chain
journey also follows the frontend's separate api.data.unlink intent.

Permission execution follow-up (owner requested immediate unification): remove
the duplicate request-middleware group gate and converge the four legacy run
overrides onto BaseIntentHandler.run. Keep request scope/navigation and native
ACL/record checks. Verify one real policy decision per authenticated CRUD call,
fresh denial on a subsequent execution, and uniform run inheritance across the
installed handler registry. Prior 24-target iteration passed at receipt
`.runtime/frontend-dev-validation/executions/20261130T175837Z-4176350-354627928/receipt.json`;
this predates the permission follow-up and is not evidence for the new candidate.

Follow-up evidence: 58 permission/legacy-body unit tests, 5 dispatcher/registered
handler ORM tests, 54 business-role ORM tests (including one real decision per
CRUD execution), and 101 capability ORM tests passed. Incremental selection
initially lacked three legacy-handler mappings; those paths now select the
registered permission target. The next iteration stopped at a stale design
source hash for intent_permission.py (baseline/evidence defect, PIT-057). Native
permission ownership remains unchanged in that design; only its source fingerprint
was refreshed. Full remaining incremental validation and remote CI are pending.

The resumed iteration passed 23 executed targets before the assembled-cache pin
guard rejected the changed authorization inputs (PIT-009). Bump the existing
assembled contract cache from v159 to v160 and re-pin source evidence so stale
permission projections cannot survive the change. No authorization-decision cache
was introduced. Validate the repaired guard and remaining affected checks.

Final local follow-up: repaired cache/assembler, contract design, stable projection
and generated-evidence preparation all passed. The final cache-version-only
follow-up uses targeted checks; no full final iteration pass is claimed. Earlier
54 business-role, 101 capability, 5 registry/dispatcher and 58 permission unit
cases establish the unchanged authorization behavior. Exact-head remote
integration and deployed browser/token acceptance remain pending.
