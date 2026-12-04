# Practice Namespace Probe Fix

## Batch identity

- Goal: `PRACTICE-NAMESPACE-PROBE-FIX-20261204`
- Branch: `fix/practice-public-entry-namespace-probe-20261204`
- Baseline: `0df11babbd9cd4206d507bc9efb859d98537f41d`
- Formal Product Layer: P4
- Layer Target: platform namespace projection container identity
- Module: `daily_runtime_ops`
- Reason: the probe must execute Odoo, not PostgreSQL
- Why not elsewhere: this is an ops command construction defect
- Blast radius: platform container derivation and one regression

## Failure

The first post-merge release plan failed with:

```text
exec: "odoo": executable file not found
```

The route-entry probe used `platform.cluster.container`, which names
`sc-platform-control-dev-db-1` (PostgreSQL). The Odoo application container is
derived from the declared compose project:

```text
<compose-project>-odoo-1
```

## Results

- `verify.daily.runtime.namespace.route_entry.unit`: PASS, 9 tests.
- Command-construction regression rejects the database container name.
- PIT-102 records the cluster-versus-application container distinction.
