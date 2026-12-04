# Daily Tenant Customer Bootstrap Environment Context 01

## Batch identity

- Goal: `DAILY-TENANT-CUSTOMER-BOOTSTRAP-ENV-CONTEXT-01-20261205`
- Branch: `fix/tenant-customer-bootstrap-env-context-20261205`
- Baseline: `e09d573b80dba169b5a7eb1839d5973a87d94ef1`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: signed customer bootstrap temporary Odoo environment
- Module: `daily_runtime_ops`
- Standard vs User-Specific: platform delivery verification mechanism
- Why Here: the P4 transport constructs the temporary signed-import environment
- Why Not Elsewhere: registration and platform semantics are unchanged
- Blast Radius: one environment construction expression and its focused regression

## Defect

The first real apply reached the target and stopped before registration with:

```text
AttributeError: 'Environment' object has no attribute 'with_context'
```

Readback confirmed the transaction rolled back: no business company,
registration, importer membership or company-scope change was committed.

## Required behavior

Construct the temporary user environment with:

```python
env(user=admin, context={...})
```

and not through an unsupported `Environment.with_context` call.

## State boundaries

- Batch: affected local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Deployment: no practice bootstrap write was committed
- User acceptance: ordinary password login remains pending

## Rollback

Revert the environment construction correction. Bootstrap stops before
registration and commits no customer state.

## Local evidence

- `verify.daily.runtime.tenant.customer_bootstrap.unit`: 9 tests passed.
- `make ci.local.iteration`: 2 required targets and 27 observed tests passed.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T200624Z-2617291-866360847/receipt.json`.
