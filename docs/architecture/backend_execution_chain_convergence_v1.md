# Backend Execution Chain Convergence v1

Status: Phase 1 registration, execution-family, transport and mutation-authority
enforcement implemented; direct-route migration remains in progress.

## 1. Objective

The backend must expose one normative execution chain for authenticated product
operations:

```text
HTTP transport
  -> request identity and tenant namespace
  -> intent resolution
  -> native permission gate
  -> handler-family gate
  -> model-owned command or projection
  -> transaction and response envelope
```

The purpose is not to minimize handler count. The purpose is to give every
execution one transport, one intent identity, one authority owner, one fact
owner and one transaction boundary.

## 2. Execution families

| Family | Allowed entry | Authority | Permitted implementation |
| --- | --- | --- | --- |
| Projection read | Intent transport | Published contract, native ACL/record rules, projection service | Registered query/projection handler |
| Native CRUD | Closed generic intents | `NativeOperationProxy`, native ACL/record rules and model guards | No model-specific public CRUD intent |
| Native business command | `execute_button` with a Contract V2 action identity | Native action permission, fresh record/company scope, model method and business guard | Model-owned object/method execution |
| Configuration lifecycle | Explicit configuration intent | Configuration role plus scope and lifecycle guards | Service-backed configuration command; no generic proxy |
| Collaboration command | Explicit collaboration intent | Native mail/attachment ACL and record rules plus collaboration policy | Service-backed command |
| File transport | Registered upload/download intent or transport | Native attachment/target permissions and file policy | No generic ORM mutation |
| Authentication | Authentication-only public protocol | Credential/session authority | Explicitly excluded from business intent execution |
| Platform operations | Separate control-plane protocol | Platform control authority | Never mixed with tenant business operations |

The closed generic execution surface remains:

```text
api.data
api.data.create
api.data.write
api.data.unlink
api.data.batch
api.data.import
api.onchange
execute_button
```

`api.data.import` is a specialized collection command because it uses Odoo's
import kernel; it is not a reason to add model-bound public CRUD intents.

## 3. Non-negotiable rules

1. Authenticated business/product operations enter through one intent
   transport. A second HTTP business API is not a compatibility convenience.
2. Controllers decode, authenticate, select the tenant namespace, call the
   intent pipeline and encode the response. They do not own business decisions.
3. Every executable handler declares one execution family, its authority
   sources, mutation/read behavior and result contract.
4. Intent and alias ownership is unique. Registration conflicts fail closed;
   they are not overwritten with a warning.
5. Generic CRUD intent names do not contain an Odoo model name. A model is
   request and contract data, never public intent identity.
6. User-facing document transitions use `execute_button` over native model
   methods. Dedicated command intents remain only where the operation is not
   native document execution, such as collaboration, configuration lifecycle,
   authentication or separately governed platform operations.
7. `BaseIntentHandler.run()` remains the only handler authorization entry.
   Handlers implement `handle()` and cannot override `run()`.
8. Native ACLs and record rules are always enforced in the actor environment.
   A superuser environment may support explicitly read-only metadata/projection
   work, but cannot authorize a mutation.
9. The intent controller owns transaction commit/rollback and the response
   envelope. Direct business endpoints must not create a parallel transaction
   or error contract.
10. Configuration, collaboration and file commands retain their semantic
    command identity; they must not be flattened into `api.data.write`.

## 4. Static discovery baseline

The initial scan was performed on
`main@363154ec7f4dfcfbefa8744e08ea5f2230433981`.

| Fact | Count | Interpretation |
| --- | ---: | --- |
| Controller routes in `smart_core` and `smart_construction_core` | 51 | One declared intent transport plus 50 other routes; each needs classification |
| Routes with `auth=public` | 40 | Includes authentication, activation and operational entries; `public` alone is not an exception |
| Routes with `auth=user` | 11 | Some are business/read surfaces that must be reconciled with the intent transport |
| Static `INTENT_TYPE` class declarations | 172 | 122 in `smart_core`, 50 in `smart_construction_core`; includes computed constants and non-registered classes |
| Handler files containing direct `create`/`write`/`unlink` calls | 27 | 112 call sites; classify ownership before retaining or moving them |
| Duplicate static intent declarations | 3 | `app.catalog`, `app.nav`, `app.open` exist in core and construction; construction copies are not in the active contribution map |

These are static facts, not a complete runtime registry audit. A governed
runtime scan is required after taxonomy confirmation because 45 `INTENT_TYPE`
declarations are computed from constants and extension loading is
database-configurable.

## 5. Confirmed structural gaps

### G-01 Parallel business HTTP routes

`/api/v1/intent` is the declared business transport, but direct user-auth routes
still perform capability, metadata, menu, preference and button operations.
They bypass the intent controller's common authentication, permission,
transaction and response path unless they explicitly reproduce it.

Highest-priority examples:

- `/api/execute_button`
- `/api/portal/execute_button`
- `/api/contract/portal_execute_button`
- `/api/contract/capability_matrix`
- `/api/contract/portal_dashboard`
- `/api/meta/describe_model`
- `/api/meta/project_capabilities`
- `/api/preferences/get`
- `/api/preferences/set`
- `/api/menu/tree`
- `/api/user_menus`
- `/api/menu/navigation`
- `/api/insight`

Some may be legitimate compatibility or portal transport. They remain gaps
until each has an explicit owner and successor.

### G-02 Duplicate handler declarations

`app.catalog`, `app.nav` and `app.open` have core implementations and additional
construction-module classes. The latter are not currently registered by the
construction contribution map, so the platform handler is the runtime owner.
The duplicate source objects still create false ownership.

### G-03 Handler registry does not define responsibility

The registry tracks intent names and aliases, but handlers do not expose a
required execution-family declaration. Reviewers therefore cannot
mechanically answer whether a handler is projection, native CRUD, command,
configuration, collaboration, file or infrastructure.

### G-04 Direct ORM mutation remains broad

The generic CRUD surface correctly routes through `NativeOperationProxy`.
Outside that surface, 27 handler files contain 112 direct mutation calls. Many
are valid configuration or domain-command implementations, but the system
does not distinguish:

- service-owned configuration lifecycle;
- domain command with its own model guard;
- duplicated CRUD wrapper;
- unauthorized or superuser mutation path.

Every call site must be classified before any mechanical rewrite.

### G-05 Superuser environment is available to every handler

`BaseIntentHandler` constructs `su_env` for every handler. Read-only projection
and metadata parsing have legitimate uses, but mutation handlers must be
mechanically prevented from using it as an authorization bypass.

### G-06 Alias ownership is split

Canonical aliases exist in both the HTTP dispatcher and handler `ALIASES`
metadata. The layers can drift and do not share one duplicate-detection
contract.

### G-07 Transport exceptions are undocumented

Authentication activation, password recovery, runtime version and platform
operations can legitimately use separate protocols. The exception set is
currently discovered from decorators rather than declared for review.

## 6. Required convergence sequence

### Phase 0: Fact baseline and taxonomy confirmation

- inventory controllers, runtime handlers, aliases, execution families and
  direct mutation sites;
- review the actual registry in a governed runtime;
- confirm exception classes and command ownership.

No product behavior changes in this phase.

### Phase 1: One transport and one identity registry

- canonical transport registry;
- duplicate intent/alias registration fails closed and publishes canonical and
  alias ownership atomically;
- handler-family declaration is required;
- every other route is retired, delegated or infrastructure-only;
- direct mutation use declares its owner and reason.

The identity half of Phase 1 is implemented: both platform auto-registration and
extension loading now reject duplicate canonical names, alias/canonical
collisions, duplicate aliases within one declaration, and extension entries that
were not declared by the handler. The atomic registration boundary prevents a
failed alias from leaving a partial canonical entry.

The execution-family half is also implemented. Every concrete handler resolves
one of the eight families through a declarative P0 contract before the unified
`run()` authorization entry. Generic intents, configuration intents, native
source authority, authentication, collaboration, files and platform operations
are classified before the generic write fallback. Each resolved contract records
whether the family is mutation-capable, which transport owns it, its source
kind and authorities, its result envelope and the mandatory native permission
boundary. Explicit handler declarations are validated; unknown values fail
closed.

The transport registry now requires every controller class to declare one
execution transport. The current 51 routes resolve as one business intent entry,
10 authentication routes, 20 platform-control routes, three public product
catalog routes, one runtime reference and 16 explicitly frozen direct-business
compatibility routes. New direct-business routes fail the guard; retiring one
requires removing its exact baseline entry. The 16 compatibility routes are
migration debt, not an alternate supported execution model.

Mutation authority is now enforced by the execution-family contract. The
ordinary `su_env` property raises for every mutation-capable family. A
mutation-capable handler may opt into `metadata_env` only for explicitly
read-only projection and route-authority work; `execute_button` is the sole
current declaration and uses that environment only to load the action contract.
The final object/button execution still uses the actor `env`, native ACLs and
record rules.
execution transport. The current 51 routes resolve as one business intent entry,
10 authentication routes, 20 platform-control routes, three public product
catalog routes, one runtime reference and 16 explicitly frozen direct-business
compatibility routes. New direct-business routes fail the guard; retiring one
requires removing its exact baseline entry. The 16 compatibility routes are
migration debt, not an alternate supported execution model.

### Phase 2: Retire duplicate business routes

- migrate or reject direct business endpoints;
- retained compatibility transports delegate through the intent pipeline;
- preserve only authentication, file transport and platform-control exceptions.

### Phase 3: Converge execution handlers

- native CRUD remains in the closed generic intents;
- document transitions use `execute_button` and model methods;
- projection reads converge on the generic contract/projection path;
- configuration, collaboration and file commands retain command identity and
  move business logic behind explicit services.

### Phase 4: Enforce the final boundary

- no unclassified handler;
- no duplicate intent or alias;
- no second authenticated business HTTP entry;
- no mutation through `su_env`;
- no new model-bound public CRUD intent;
- static and runtime registry inventories agree.

## 7. Decisions required before implementation

1. Authentication activation/password recovery, runtime version, file
   transport and platform operations are the only non-business-intent HTTP
   exceptions.
2. P1 domain commands representing genuine model-owned methods execute through
   `execute_button`; configuration, collaboration and file commands retain
   dedicated intent identities.
3. Compatibility routes may temporarily delegate to the intent pipeline, but
   cannot retain independent business logic.
4. `su_env` is unavailable to mutation handlers and allowed only for explicitly
   classified read-only metadata/projection work.

The fail-closed identity registry is implemented without relying on these
remaining ownership decisions. Transport migration, execution-family assignment
and mutation-environment enforcement remain pending until the command taxonomy is
fixed.
