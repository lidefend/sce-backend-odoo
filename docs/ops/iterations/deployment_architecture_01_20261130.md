# Deployment Architecture 01

## Batch identity

- Goal: `DEPLOYMENT-ARCHITECTURE-01-20261130`
- Branch: `release/deployment-architecture-01-20261130`
- Baseline: `f60bda8dfea5538797f15a2fbb3fb0ac7b541285`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: formal release deployment architecture and offline contract guard
- Reason: unify database governance, runtime identity, routing, release identity and recovery boundaries before production implementation
- Why not elsewhere: the work defines deployment authority and verification; it does not change Odoo business semantics or frontend rendering
- Blast radius: new deployment architecture documents, topology/gap data and one offline verifier; no runtime or production write

## Current outcome

The approved target is a platform control plane plus one independent database and
runtime lifecycle unit per customer tenant. Industry capability remains a versioned
product asset, not a transaction database. The current repository and daily server
were inspected read-only to distinguish target architecture from observed state.

## Research evidence

- Authority commit: `f60bda8dfea5538797f15a2fbb3fb0ac7b541285`
- Daily server: `sc-root` (`hcss-ecs-0d01`)
- Platform control database: `sc_platform_control`, loopback-only entry ports `18082/18083`
- Demo tenant: `sc_demo`, public unified entry `18081`
- Customer development tenant: `sc_tenant_baosheng_dev`, direct local ports `18090/18091`, no declared `/t/baosheng` namespace
- Platform database registry: two declared tenants, no active lifecycle transition
- Current paired recovery tool requires DB dump, filestore archive and manifest; observed duty backup directories contain only `database.dump`
- Current daily runtimes use mutable local images and source mounts; these are not production release identities
- No formal production Compose stack is currently running

## Validation

The architecture documents are checked by
`make verify.deployment.architecture.contract`. The check is offline and does not
read or write a database, container, volume, credential or remote environment.

Results:

| Entry | Result | Scope |
|---|---|---|
| `make verify.deployment.architecture.contract` | PASS, 13 tests | topology, invariants, gap priorities and evidence paths |
| `make ci.local.iteration` | PASS, 5 governance targets | changed-path planning and registered checks |
| `make audit.verification.lane_coverage.check` | PASS | verification surface remains within the frozen baseline |
| `make verify.guard.registry` | PASS, 25 tests | new verifier is referenced by a Make target |
| `make verify.docs.links` | PASS, 5 tests | document links resolve |

Run receipt:
`.runtime/agent-runs/DEPLOYMENT-ARCHITECTURE-01-20261130/deployment_architecture_contract.json`.

`make verify.docs.all` was also inspected and stopped in
`verify.identity.architecture.audit.unit`: that historical test compares the
current product source with fixed audit baseline `2a99f01c55af1c1cee01bc29d280fa5cc777b12f`.
This candidate changes no `addons/**` or `frontend/**` files. The failure is outside
this batch's affected set and is not used as acceptance evidence.

## State boundaries

- Batch: local implementation verified
- Mainline: not integrated
- Deployment: not changed
- User acceptance: not applicable

## Next exact step

Run the deployment architecture contract check, review the P0 gap list, and then
create a separate production-contract generalization batch.
