# Daily Tenant Customer Bootstrap Registration Readback 01

## Batch identity

- Goal: `DAILY-TENANT-CUSTOMER-BOOTSTRAP-REGISTRATION-READBACK-01-20261205`
- Branch: `fix/tenant-customer-bootstrap-registration-readback-20261205`
- Baseline: `9d7ae51823ef13e30d8a82319d75c78b7303021e`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: signed customer development bootstrap registration readback
- Module: `daily_runtime_ops`
- Pitfall: `PIT-104`

## Defect

The signed practice apply passed capability validation, registration creation
and native password authentication. It then failed while reading the newly
created `sc.tenant.company.registration` after the administrator's temporary
importer groups had been replaced:

```text
AccessError: Tenant Company Registration
```

The registration recordset had been created through the temporary signed-import
environment. That environment correctly lost access when the importer group was
removed, so using it for later readback violated the product ACL.

The transaction rolled back. Official readback then failed with
`TCB_REGISTRATION_NOT_PROVISIONED`, confirming no registration was committed.

## Required behavior

- Use the temporary import environment only for the signed registration create.
- Immediately rebind the created record through the privileged transport
  recordset.
- Perform post-provisioning readback only through that privileged recordset.
- Keep the importer ACL unchanged.

## Verification responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| Exact base/head identity | required | Git preflight and run record | Bind the P4 transport to main `9d7ae518` |
| Owning module baseline | excluded | no ORM target | No Odoo model, service, handler, permission or frontend behavior changes |
| Existing affected test family | required | `verify.daily.runtime.tenant.customer_bootstrap.unit` | The existing focused suite owns this embedded apply program |
| Focused changed behavior | required | same target | Registration rebinding is asserted in the generated program |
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
  `.runtime/frontend-dev-validation/executions/20261204T211806Z-3090362-850368287/receipt.json`.
- Run-scoped unit receipt:
  `.runtime/agent-runs/DAILY-TENANT-CUSTOMER-BOOTSTRAP-REGISTRATION-READBACK-01-20261205/tenant_customer_bootstrap.json`.

## Rollback

Revert the registration rebinding correction. The bootstrap fails closed before
commit and does not weaken the signed-import ACL.
