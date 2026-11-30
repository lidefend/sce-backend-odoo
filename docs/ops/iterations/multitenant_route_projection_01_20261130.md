# Multi-tenant Route Projection 01

## Batch identity

- Goal: `MULTITENANT-ROUTE-PROJECTION-01-20261130`
- Branch: `release/deployment-architecture-01-20261130`
- Baseline: `695863f63e8b7ca165eb3e3b100b23872167cbfb`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: production gateway namespace projection
- Reason: replace one-default-tenant Nginx routing with a deterministic manifest of declared upstreams
- Why not elsewhere: the gateway consumes platform namespace facts; it must not infer tenant identity from the request or a database
- Blast radius: route manifest parser, generated map, gateway template and offline tests; no live gateway change

## Required behavior

The manifest contains platform-control and tenant entries with immutable
`namespace_id`, mutable path alias and declared upstream. It contains no
physical database identity. Rendering produces one upstream map covering every
declared namespace and deterministic route identity.

## State boundaries

- Batch: local implementation verified
- Mainline: not integrated
- Deployment: not changed
- User acceptance: not applicable

## Results

| Entry | Result | Scope |
|---|---|---|
| `make verify.production.route_manifest` | PASS, 12 tests | manifest validation, deterministic maps, unsafe upstream and namespace refusal |
| `make verify.deployment.architecture.contract` | PASS, 13 tests | updated P0 gap matrix |
| `make ci.local.iteration` | PASS, 5 governance targets | routing projection and repository governance |
| `make verify.docs.links` | PASS, 5 tests | deployment documentation links |

The generated Nginx map contains one upstream for every declared namespace and
no default tenant upstream. The route manifest rejects physical database fields,
duplicate namespace identity, duplicate aliases and duplicate upstreams.

## Next exact step

Enroll the customer tenant's immutable namespace in the platform control
registry and render the live route manifest from that authoritative fact.
