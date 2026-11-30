# Production Deployment Architecture v1

Status: target baseline for formal release, pending implementation
Baseline commit: `f60bda8dfea5538797f15a2fbb3fb0ac7b541285`
Chinese version: [deployment_architecture_v1.md](deployment_architecture_v1.md)

This document defines the target production deployment architecture. It does not
authorize deployment, database creation, migration, restore, container changes
or production data writes. Database roles and lifecycle remain governed by the
[database architecture policy](../governance/database_architecture_policy.md).

The machine-readable topology is
[deployment_topology_v1.json](deployment_topology_v1.json), and release gaps are
tracked in [deployment_gap_matrix_v1.json](deployment_gap_matrix_v1.json). The
three files are jointly checked by
`make verify.deployment.architecture.contract`.

## Core decisions

```text
DEPLOYMENT_MODEL=PLATFORM_CONTROL_PLANE_PLUS_TENANT_RUNTIME
PLATFORM_CONTROL_DATABASE_INDEPENDENT=true
ONE_FORMAL_CUSTOMER_TENANT_ONE_DATABASE=true
INDUSTRY_TRANSACTION_DATABASE_FORBIDDEN=true
ONE_HUMAN_USER_ONE_DATABASE=false
ONE_ODOO_RUNTIME_ONE_DATABASE=true
CLIENT_DATABASE_SELECTION_FORBIDDEN=true
```

The system has six distinct boundaries: code modules, runtime instances,
databases, enterprise data, file storage and release identity. A module is not
a database. A tenant is not a human user. An industry capability is a versioned
product asset, not a shared transaction database.

## Topology

```text
DNS / TLS / Public Gateway
├── /platform-admin -> Platform Edge -> Platform Odoo -> sc_platform_control
├── /t/<tenant-alias> -> Tenant Edge -> Tenant Odoo -> Tenant DB + Filestore
└── unknown / missing namespace -> explicit refusal
```

The public gateway owns TLS and namespace routing. Each tenant edge joins the
shared entry network and its own private tenant network. Odoo, PostgreSQL and
Redis are never directly attached to the public entry. The same immutable
frontend artifact can serve all tenants; tenant edges are routing instances,
not separate frontend source trees.

The platform control plane has an independent Odoo instance, control database,
database role, Redis scope, filestore, sessions, temporary storage, logs, backup
scope and release identity. It stores tenant registration, route aliases,
product and industry versions, entitlements, lifecycle tasks, release identity,
health metadata and audit indexes. It never stores customer business records or
attachments.

## Tenant and industry boundaries

Each formal customer tenant receives one Odoo runtime and one business database,
plus independent filestore, sessions, temporary storage, logs, backup and restore
scope. Multiple natural users share the tenant database and are isolated by
company, role, ACL, record rules and business membership.

Industry models, rules, templates, dictionaries, reports and frontend contracts
are signed, versioned product assets installed into tenant databases. There is
no shared writable industry transaction database, no cross-tenant ORM relation,
no cross-database foreign key and no cross-tenant attachment reference.

Customer modules are separately versioned, hashed and delivered into tenant
databases. Enterprise configuration remains tenant data. Module uninstall or
upgrade must not silently erase customer records or attachments.

## Entry and identity

The only routing authority is:

```text
path -> namespace alias -> immutable namespace_id -> declared upstream
-> target Odoo instance -> exact database -> native authentication
-> namespace/audience-bound token
```

Client database hints and query parameters are rejected, not interpreted.
Unknown, missing, suspended or conflicting namespaces fail closed. Platform
management, tenant configuration management and technical break-glass access
remain separate responsibilities.

The route used by Nginx is generated from the platform control facts and
published as an immutable route projection. It is not queried from a database
on each request. Publishing must validate aliases and upstreams, generate a
route version and configuration hash, atomically reload, and retain the prior
route version for rollback.

## Release identity

Odoo image digest, frontend digest, product release manifest, industry package,
customer package, tenant module set, local effective release snapshot, route
version and recovery point are distinct identities. Each deployment produces a
tenant release descriptor binding all of them to the tenant, environment,
namespace, runtime, database UUID and storage scope.

A database name alone is never a target identity. Every write or restore must
bind environment, responsibility, tenant, cluster/instance, database and storage.

## Control communication and persistence

The platform does not use cross-database ORM access to read or write tenant
business records. It exchanges lifecycle task envelopes and result receipts.
Detailed logs and backups remain in controlled operations storage; business
facts remain in tenant databases.

Redis stores only rebuildable cache, queue and temporary state. A complete
recovery point requires the PostgreSQL backup, matching filestore, manifest,
checksums, release identity and tenant/environment identity. A database-only
directory is not a recovery point.

## Deployment forms

Development, acceptance, platform, tenant and formal production release use the
same component family but separate identities and authority. A tenant or
platform unit may start with its own PostgreSQL container. A later shared
database cluster must preserve independent databases, roles, filters, filestore
and restore scopes.

## First production release gates

Production release is not ready until all of the following are proven:

- production contracts no longer require platform and tenant databases to be colocated;
- production target identity is tenant-manifest driven rather than hardcoded to one database;
- every formal tenant has a declared namespace and generated route;
- direct Odoo entry paths cannot bypass the public gateway;
- lifecycle states match live runtime and authoritative readback;
- the control plane holds product catalog, tenant versions, entitlements and release tasks;
- every tenant has a release descriptor;
- a missing valid release snapshot fails the whole production navigation and action surface closed;
- production uses immutable images and module artifacts, without source mounts;
- every tenant has a paired recovery point and successful isolated restore drill;
- platform administration does not imply business-data access;
- cross-tenant authentication, session, API and data-denial tests pass.

The execution order is architecture freeze, contract generalization, route
generation, control/tenant deployment and restore proof, first-tenant release,
then second-tenant onboarding. PostgreSQL clustering, object storage and high
availability remain later scale decisions.
