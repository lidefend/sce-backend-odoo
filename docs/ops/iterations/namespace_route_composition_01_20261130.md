# Namespace Route Composition 01

## Batch identity

- Goal: `NAMESPACE-ROUTE-COMPOSITION-01-20261130`
- Branch: `release/deployment-architecture-01-20261130`
- Baseline: `fc8f663d8af08b053de003b8df5f0f5945c433f0`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: namespace projection plus runtime upstream binding composition
- Reason: connect control-plane namespace facts to the deterministic route manifest without exposing database names
- Why not elsewhere: composition is a deployment projection, not Odoo business logic or frontend behavior
- Blast radius: route manifest composer and tests; no database, gateway or service write

## State boundaries

- Batch: local implementation verified
- Mainline: not integrated
- Deployment: not changed
- User acceptance: not applicable

## Results

| Entry | Result | Scope |
|---|---|---|
| `make verify.production.route_manifest` | PASS, 19 tests | projection/binding composition, active namespace closure and route rendering |
| `make verify.deployment.architecture.contract` | PASS | updated P0 evidence |
| `make ci.local.iteration` | PASS | affected governance and release checks |

The composer rejects stale or extra upstream bindings, duplicate duty/upstream
identities, environment drift, missing tenant identity, and any physical
database field in either input document.

The control-plane projection includes `tenant_key` in addition to the immutable
namespace identity, alias, audience, lifecycle and duty. Active tenant rows must
carry that key and it must exactly match the upstream binding's `tenant_id`;
the platform-control namespace must not carry a tenant key. These checks prevent
a registered tenant namespace from being routed to another tenant's upstream.

## Next exact step

Add the controlled namespace registration entry and enroll the formal customer
namespace in the platform control database.
