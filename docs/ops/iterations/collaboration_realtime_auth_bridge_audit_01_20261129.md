# Collaboration realtime authentication bridge audit 01

## Scope

- Baseline: `a6afb9f25ef88b9e1ab03fdc031a1685db4e9688`
- Branch: `audit/collaboration-realtime-auth-bridge-20261129`
- Formal Product Layer: P0
- Layer Target: JWT identity to Odoo realtime session handoff
- Modules: `smart_core`, `frontend`

## Objective

Determine whether, and how, the existing JWT-authenticated custom frontend can
obtain a bounded Odoo session suitable for native WebSocket authentication
without creating a second identity or permission authority.

## Required evidence

- JWT claims and validation.
- Odoo session lifecycle and cookie rules.
- Namespace and database binding.
- Company and role switching semantics.
- Logout, token revocation and session invalidation.
- Session fixation, CSRF, SameSite and cross-origin constraints.
- Handoff alternatives and their failure modes.

## Exclusions

- No product code changes.
- No cookie, credential or runtime configuration changes.
- No database or persistent runtime writes.
- No WebSocket client, collaboration realtime contract or deployment.

## Environment and evidence identity

- Odoo: `17.0-20260630`
- Repository baseline: `a6afb9f25ef88b9e1ab03fdc031a1685db4e9688`

Source hashes:

| Source | SHA-256 |
| --- | --- |
| `addons/smart_core/security/auth.py` | `7a4a7452a783839156d09d49bf1b9b2da492e365d90d770d5567d1cccf8f64d8` |
| `addons/smart_core/security/credential_service.py` | `8d946106362565e4e6fdecd277b24fb6fc10d84f14f4b9bdfba696965a3de7e3` |
| `addons/smart_core/handlers/login.py` | `a18ef78ec59af7ebe4ea2ba9a932a7e09d1b537d224955c81fdba2150504642e` |
| `addons/smart_core/security/namespace_resolver.py` | `e3464a8041128676b8cf5602582fb189b405df60a1a0cadeac858a8493d40865` |
| `frontend/apps/web/src/api/client.ts` | `f992d272bddf128737330bce2e086c822e5b76c1f28cc7627080879c5ec792ef` |
| `config/nginx/templates/default.conf.template` | `7d2736f2beed12aa860cbcbd6c63025cd54fee8069cd366e038a6db594b58534` |
| Odoo `http.py` | `7848eef26e2c60c01dbac0f12b62888552334eaf3e6322197408ff3463afdc3b` |
| Odoo `service/security.py` | `17879ab8e6b6be909a855e5bdc2fbf4aceff045d1ee4070b34acf2affca7e31e` |
| Odoo `base/models/res_users.py` | `8c4d7a3f8c697695df5f87352961f599f0b794b3fec6c95da32152ade9c23258` |

## Current JWT identity

The interactive JWT contains:

- `user_id`, `db`
- `company_id`, `allowed_company_ids`
- `role_xmlids`
- `principal_type=human`, `auth_method=password`
- `scope=interactive`
- `token_version`, `credential_epoch`
- immutable `namespace_id` and namespace `aud`
- `iat`, `exp`, `jti`

`get_principal_from_token()` revalidates:

- Bearer syntax and signature;
- namespace, audience and database against the entry namespace;
- active user and current `token_version`;
- current company authorization and exact current role XML IDs;
- credential state for machine credentials.

The token is stored in tab-scoped `sessionStorage`. API requests use
`Authorization: Bearer` and `credentials: 'omit'`; no Odoo session cookie is
created or sent.

## Current login boundary

The login handler authenticates credentials and returns only:

- JWT;
- user/company/role projection;
- bootstrap intent;
- resolved login namespace identity.

It does not call `request.session.authenticate()`, `Session.finalize()` or any
other API that installs an authenticated Odoo session.

Therefore an Odoo WebSocket opened by the current browser is a public session.

## Odoo session facts

Odoo sessions are server-side objects addressed by the `session_id` cookie.
Native authentication stores at least:

- `db`
- `login`
- `uid`
- `context`
- `session_token`

`Session.finalize()` sets `should_rotate=True`; the response layer then rotates
the SID and writes an HttpOnly `session_id` cookie.

`service.security.check_session()` compares
`res.users._compute_session_token(sid)` with the stored `session_token`. The
native computation binds the SID to selected user fields; it does not bind the
JWT `exp`, `jti`, credential epoch or namespace.

Consequences:

- Copying a JWT-validated user into an Odoo session creates a second,
  longer-lived authentication artifact.
- Bumping the JWT `token_version` does not invalidate that Odoo session.
- Clearing the frontend JWT does not close an existing WebSocket.
- A standard Odoo session cookie is not route-specific unless the deployment
  deliberately scopes its path.

## Namespace and cookie boundary

Nginx already scopes upstream `session_id` Path=/ to the public entry prefix:

- `/t/<namespace>/` for tenant entry;
- `/platform-admin/` for platform duty;
- `/` only for the default route.

This prevents two namespaces from overwriting each other's session cookie, but
it does not make the session realtime-only. Under the tenant prefix, the same
cookie would also be eligible for `/web`, `/mail`, `/longpolling` and other
routes unless additional route-level restrictions are introduced.

Current Odoo `_save_session()` sets the session cookie HttpOnly but does not
explicitly set `Secure` or `SameSite`. A realtime handoff cannot rely on native
defaults alone; cookie policy must be explicit.

## Company and role switching

The custom UI changes company/business scope by updating `recordContext` and
rerunning `system.init`. It does not rotate the JWT.

The JWT already carries the complete allowed-company set and exact current role
XML IDs. A realtime handoff would therefore need an explicit company parameter
validated against `allowed_company_ids`, and it would need to receive a new
context after a company switch.

More importantly, the existing Odoo session `context` may differ from the
selected custom-frontend company if `Session.finalize()` uses the user's Odoo
default context. A handoff implementation must set and prove the effective
company context rather than assume it.

Role switching is not a first-class session switch in this product. Role
changes invalidate JWT `token_version`; a realtime session must consume the same
invalidating fact.

## Logout and revocation gaps

Current `auth.logout` performs two independent actions:

1. logs out `request.session` when a cookie session reaches the request;
2. bumps `res.users.token_version`, invalidating existing JWTs.

Because the frontend API uses `credentials: 'omit'`, step 1 cannot clear a
cookie-only realtime session. Step 2 does not invalidate Odoo session token
signatures under the native `_get_session_token_fields()`.

An authenticated WebSocket already open would therefore continue receiving
partner-channel notifications after JWT logout unless a separate server-side
revocation and connection-close mechanism is implemented.

## Handoff alternatives

| Alternative | Decision | Reason |
| --- | --- | --- |
| Add authenticated Odoo session during current login | rejected | creates broad `/web`/`/mail` session authority; no route isolation; current API credentials contract changes |
| Exchange JWT for standard `session_id` immediately before WebSocket | rejected as currently designed | requires SID rotation, route-specific cookie scope, company-context synchronization, logout propagation and server-side expiry/revocation enforcement |
| JWT cookie accepted directly by a custom WebSocket auth extension | rejected for first slice | requires custom authentication inside Odoo WebSocket; expiry/revocation still must be enforced on an established connection |
| JWT in query string or WebSocket subprotocol | rejected | leaks credentials and has no native Odoo support |
| JWT-authenticated Odoo Bus poll adapter | recommended first bridge | every request revalidates namespace, user, token version, role and expiry; no cookie or session-fixation surface; reuses `bus.bus` |
| Native Odoo WebSocket with a future dedicated realtime ticket | deferred research | can be considered only after evented runtime and a server-enforced ticket lifecycle exist |

## Recommendation

Do not implement JWT-to-standard-Odoo-session handoff in the next batch.

The minimal safe bridge for the current architecture is a P0 Odoo Bus poll
adapter:

1. Authenticate every request through the existing JWT principal resolver.
2. Require `principal_type=human` and `scope=interactive`.
3. Reject namespace/database/audience mismatch using the existing entry
   resolver.
4. Use only the authenticated user's own partner channel; accept no arbitrary
   channel list from the client.
5. Poll `bus.bus._poll()` from a caller-provided last notification ID.
6. Return typed notification envelopes plus the highest observed Bus ID.
7. Treat events only as invalidation signals for the authoritative
   `chatter.timeline`.
8. Reject expired/revoked JWTs on every poll; no authentication survives a
   request boundary.
9. Declare the degraded near-realtime mode in Contract V2 rather than claiming
   WebSocket delivery.

Suggested initial latency target is a short interval with request coalescing and
page visibility suspension. The interval is a transport policy and must be
declared by P0, not guessed by the frontend.

## True native WebSocket prerequisites

If the product later requires native push, a separate design must first provide:

- a governed Odoo evented listener;
- a realtime-only ticket or cookie with a path no broader than the WebSocket
  routes;
- SID rotation and fixation protection;
- explicit Secure, HttpOnly and SameSite policy;
- server-side binding to JWT `exp`, `jti`/token version, namespace, audience and
  company scope;
- expiry and revocation enforcement for already-open connections;
- company/user switch semantics across tabs;
- exact tests proving a revoked JWT cannot continue receiving events.

## Status

Audit complete. No product code, schema, session, cookie, data or runtime state
was modified.

The safe next implementation candidate is a JWT-authenticated Bus poll adapter.
Standard Odoo session handoff and native WebSocket remain deferred until their
security prerequisites are separately approved and implemented.
