# Daily Tenant Customer Bootstrap 01

## Batch identity

- Goal: `DAILY-TENANT-CUSTOMER-BOOTSTRAP-01-20261205`
- Branch: `fix/tenant-customer-bootstrap-20261205`
- Baseline: `831408cbc90f1146cb5817efb1707070aeb5ef84`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: signed first-company and administrator bootstrapping for a customer development tenant
- Module: `daily_runtime_ops`
- Standard vs User-Specific: deployment transport consuming a signed customer-specific manifest
- Why Here: the tool owns signature verification, exact duty binding, execution and readback while customer identity stays outside the product tree
- Why Not Elsewhere: direct password resets or user-group edits bypass the existing signed customer registration boundary
- Blast Radius: one bootstrap transport, focused tests, one Make entry, affected-check routing and this record

## Required behavior

The transport verifies an Ed25519-signed manifest, resolves one declared
customer development duty, reads that duty's root-owned rendered environment,
and requires `ADMIN_PASSWD` to match the signed password digest.

The explicit runtime write entry is
`make daily.runtime.tenant.customer_bootstrap`; it defaults to readback and
requires a separate apply confirmation.

Apply creates or reuses exactly one non-bootstrap company, registers it as the
customer data space through the existing signed import context, sets the
administrator password and company scope, and replaces platform groups with the
signed business role closure. Temporary importer membership is removed before
the committed readback.

Readback must prove the company registration, password, allowed companies,
desired business groups and absence of forbidden platform/importer groups.
Protected business models must remain unchanged and empty.

## Exclusions

- No production or customer-data migration.
- No custom customer module requirement for an empty tenant.
- No frontend, contract or industry semantics change.
- Local validation performs no runtime write.

## State boundaries

- Batch: affected local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Deployment: practice currently has only the bootstrap carrier company and system administrator
- User acceptance: ordinary password login not yet delivered

## Rollback

Revert the transport and do not replay an unapproved manifest. The tenant stays
at its bootstrap carrier without a customer company registration.

## Local evidence

- `verify.daily.runtime.tenant.customer_bootstrap.unit`: 9 tests passed.
- `verify.frontend.dev.incremental.unit`: 359 tests passed.
- `make ci.local.iteration`: 11 required targets and 578 observed tests passed.
- Signed practice manifest readback reached the real target and failed closed
  with `TCB_REGISTRATION_NOT_PROVISIONED`, confirming verification, exact duty
  binding and current pre-onboarding state without writing.
- Private signing material remains outside git under
  `/home/lidefend/workspace/.secure/tenant-customer-bootstrap/practice`.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T194900Z-2469881-593049688/receipt.json`.
