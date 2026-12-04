# Daily Runtime Namespace Control 01

## Batch identity

- Goal: `DAILY-RUNTIME-NAMESPACE-CONTROL-01-20261205`
- Branch: `feature/daily-runtime-namespace-control-20261205`
- Baseline: `185c70ca146dd138df8a23e83849b7b4427913c0`
- Formal Product Layer: P4
- Layer Target: platform namespace control operation transport
- Module: `daily_runtime_ops`
- Reason: the reviewed platform entry needs a Make-invoked runtime transport
- Why not elsewhere: the operation registry remains the only writer
- Blast radius: one transport script, one Make entry and focused tests

## Required behavior

- `bind_tenant_key`, `register` and `activate` are explicit operations.
- Each write requires the existing exact platform namespace confirmation.
- The reviewed namespace entry is embedded with its SHA-256, so deployment does
  not depend on a stale source mount.
- The command executes in `<platform-compose-project>-odoo-1`.
- The returned operation receipt must match duty, namespace and operation.
- Evidence is written only after the returned receipt passes validation.

## State boundaries

- Batch: targeted validation passed; freeze and independent review pending
- Mainline: not integrated
- Deployment: not changed by local validation
- User acceptance: not started

## Local evidence

- `make ci.local.iteration`: 13 required targets passed, 566 tests.
- After adding exact execution/request receipt checks, the affected three-target
  set passed again; the original full set remains valid for unaffected targets.
- `verify.daily.runtime.namespace.control.unit`: 8 tests.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T161107Z-793095-604668329/receipt.json`
- Follow-up affected receipt:
  `.runtime/frontend-dev-validation/executions/20261204T161718Z-866307-678518046/receipt.json`
- The transport rejects malformed, mismatched or no-longer-active readback instead
  of writing a success evidence file.
