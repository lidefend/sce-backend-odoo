# Daily Tenant Customer Bootstrap Capability 01

## Batch identity

- Goal: `DAILY-TENANT-CUSTOMER-BOOTSTRAP-CAPABILITY-01-20261205`
- Branch: `fix/tenant-customer-bootstrap-capability-20261205`
- Baseline: `3066c15b12c091bd5d5d6aa549820a8cba10b795`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: signed customer development bootstrap transport
- Module: `daily_runtime_ops`
- Standard vs User-Specific: platform delivery transport consuming a signed customer-specific manifest
- Why Here: the P4 transport creates the ephemeral capability supplied to the existing signed-import producer
- Why Not Elsewhere: capability verification already belongs to the signed-import producer and must not be weakened
- Blast Radius: one capability generation expression, one transport-side format guard and one focused negative test

## Defect

The real practice apply stopped before any customer write with:

```text
TPV1_SIGNED_MAINTENANCE_CAPABILITY_REQUIRED
```

The transport generated `uuid.uuid4().hex`, which is 32 lowercase hexadecimal
characters. The signed-import producer requires a full 64-character SHA-256-shaped
capability and correctly rejected the short value.

## Required behavior

- Generate the ephemeral capability with `secrets.token_hex(32)`.
- Reject malformed input before remote execution.
- Preserve the existing producer-side capability validation.
- Prove the contract with a non-zero unit suite.

## Verification responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| Exact base/head identity | required | Git preflight and run record | Bind the P4 transport to main `3066c15b` |
| Owning module baseline | excluded | no ORM target | No Odoo model, service, handler, permission or frontend behavior changes |
| Existing affected test family | required | `verify.daily.runtime.tenant.customer_bootstrap.unit` | The existing focused bootstrap suite owns this transport |
| Focused changed behavior | required | same target | Capability length and malformed input are asserted |
| Contract/schema/consumer | excluded | no shared contract target | No platform contract or consumer changes |
| Frontend lint/type/build | excluded | no frontend target | No frontend source changes |
| Runtime/browser journey | deferred | signed practice apply/readback/login | Local unit evidence cannot prove the real customer tenant |
| Remote required gates | required | exact-head PR CI | Current main integration must bind the final HEAD |

## State boundaries

- Batch: local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Deployment: both failed applies rolled back; no practice business company or registration was committed
- User acceptance: ordinary password login remains pending

## Local evidence

- `make verify.daily.runtime.tenant.customer_bootstrap.unit`: 10 tests passed.
- `make ci.local.iteration`: affected targets
  `verify.agent.ledger.unit` and
  `verify.daily.runtime.tenant.customer_bootstrap.unit` passed with 18 and 10
  non-zero assertions respectively.
- Iteration receipt:
  `.runtime/frontend-dev-validation/executions/20261204T201727Z-2692915-737347714/receipt.json`.
- Run-scoped unit receipt:
  `.runtime/agent-runs/DAILY-TENANT-CUSTOMER-BOOTSTRAP-CAPABILITY-01-20261205/tenant_customer_bootstrap.json`.

## Rollback

Revert the transport correction. The practice tenant remains at its bootstrap
carrier, and no unapproved manifest is replayed.
