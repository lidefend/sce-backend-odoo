# Daily Tenant Customer Bootstrap Password Readback 01

## Batch identity

- Goal: `DAILY-TENANT-CUSTOMER-BOOTSTRAP-PASSWORD-READBACK-01-20261205`
- Branch: `fix/tenant-customer-bootstrap-password-readback-20261205`
- Baseline: `84cf67df67b03ab29a7e286169d22942a336b494`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: signed customer development bootstrap password readback
- Module: `daily_runtime_ops`
- Pitfall: `PIT-103`

## Defect

The first signed practice apply after the capability correction reached the
credential assertion and failed with:

```text
TCB_ADMIN_PASSWORD_READBACK_FAILED
```

The transaction rolled back. Readback then stopped earlier at
`TCB_REGISTRATION_NOT_PROVISIONED`, confirming that no customer registration
was committed.

Odoo 17 declares `res.users.password` as a non-stored computed field. Its getter
returns an empty string, so calling `_crypt_context().verify` with
`admin.password` never verifies the stored hash in `res_users.password`.

## Required behavior

- Verify the target user through Odoo's native `_check_credentials` path.
- Use an Environment whose user is the bootstrapped administrator.
- Map `AccessDenied` to the explicit bootstrap failure code.
- Reject the previous computed-field verification pattern in regression.

## Verification responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| Exact base/head identity | required | Git preflight and run record | Bind the P4 transport to main `84cf67df` |
| Owning module baseline | excluded | no ORM target | No Odoo model, service, handler, permission or frontend behavior changes |
| Existing affected test family | required | `verify.daily.runtime.tenant.customer_bootstrap.unit` | The existing focused suite owns this embedded apply program |
| Focused changed behavior | required | same target | Native credential verification and removal of computed-field access are asserted |
| Contract/schema/consumer | excluded | no shared contract target | No platform contract or consumer changes |
| Frontend lint/type/build | excluded | no frontend target | No frontend source changes |
| Runtime/browser journey | deferred | signed practice apply/readback/login | Must run after protected integration |
| Remote required gates | required | exact-head PR CI | Current main integration must bind the final HEAD |

## State boundaries

- Batch: local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Deployment: failed apply rolled back; practice remains without a customer company or registration
- User acceptance: ordinary password login remains pending

## Local evidence

- `make verify.daily.runtime.tenant.customer_bootstrap.unit`: 10 tests passed.
- `make ci.local.iteration`: affected ledger, pitfall, resume and bootstrap
  targets passed with 18, 7, 7, 70 and 10 non-zero assertions.
- Iteration receipt:
  `.runtime/frontend-dev-validation/executions/20261204T210924Z-3025953-703556049/receipt.json`.
- Run-scoped unit receipt:
  `.runtime/agent-runs/DAILY-TENANT-CUSTOMER-BOOTSTRAP-PASSWORD-READBACK-01-20261205/tenant_customer_bootstrap.json`.

## Rollback

Revert the native credential readback correction. The bootstrap fails closed
before registration commits and performs no fallback password comparison.
