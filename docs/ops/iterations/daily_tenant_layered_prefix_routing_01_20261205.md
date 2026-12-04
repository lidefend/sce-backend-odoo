# Daily Tenant Layered Prefix Routing 01

## Batch identity

- Goal: `DAILY-TENANT-LAYERED-PREFIX-ROUTING-01-20261205`
- Branch: `fix/layered-tenant-prefix-routing-20261205`
- Baseline: `5b7427479c4fb0b4da33343667942bc9209782cc`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: daily public/private nginx tenant path routing
- Module: `daily_runtime_ops`
- Standard vs User-Specific: platform delivery routing mechanism
- Why Here: the generated upstream map determines which nginx face owns tenant prefix stripping
- Why Not Elsewhere: frontend and business modules must not compensate for a deployment routing error
- Blast Radius: one upstream-derived strip predicate, private duty path map, focused tests and this record

## Observed defect

After practice namespace projection and route activation:

- `GET /t/practice/` returned the SPA shell with HTTP 200;
- `GET /t/practice/api/runtime-version` returned HTTP 400
  `NS_NAMESPACE_REQUIRED`;
- demo runtime-version remained HTTP 200.

The outer serving nginx stripped `/t/practice` before forwarding to the
practice private nginx. The private map had no `map $uri $sc_path_ns`, so it
could neither recover the namespace nor strip the already-removed prefix.

## Required behavior

- When the selected upstream is the serving Odoo process, the serving nginx
  strips the tenant prefix once.
- When the selected upstream is a private tenant nginx, the serving nginx
  preserves the prefix.
- The private tenant nginx extracts its namespace from the preserved path,
  applies its own fail-closed alias/upstream maps, strips the prefix once, and
  forwards native `/api/...` to its Odoo process.

## Exclusions

- No namespace authority or database projection change.
- No frontend, contract, business or tenant data change.
- Local validation performs no runtime write.

## State boundaries

- Batch: affected local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Deployment: practice public API currently fails closed with `NS_NAMESPACE_REQUIRED`
- User acceptance: blocked on the route correction

## Rollback

Revert the strip predicate and private path map. Non-serving tenant API routes
continue to fail closed instead of reaching a tenant database.

## Local evidence

- `verify.daily.runtime.database.duty`: 65 + 35 + 176 tests passed.
- `verify.frontend.dev.incremental.unit`: 359 tests passed.
- `make ci.local.iteration`: 6 required targets and 286 observed tests passed.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T191532Z-2209616-792941401/receipt.json`.
