# Collaboration realtime Bus audit 01

## Scope

- Baseline: `e71d4f0bdeeadbde904951355c4d4e86608011c3`
- Branch: `audit/collaboration-realtime-bus-20261129`
- Formal Product Layer: P0
- Layer Target: native Odoo Bus transport and shared Vue consumer boundary
- Modules: `smart_core`, `frontend`

## Objective

Determine whether the existing Odoo 17 Bus can provide realtime collaboration
updates to the custom Vue client without introducing a second communication,
authorization or persistence system.

## Required evidence

- Server transport routes and runtime configuration.
- Browser authentication and session behavior against the current JWT client.
- Channel subscription authorization and business-record isolation.
- Event payload lifecycle, persistence and replay limits.
- Reconnect, missed-event and cross-tab behavior.
- Exact reusable Odoo APIs versus project-owned bridge work.

## Exclusions

- No product source changes.
- No database, fixture or persistent runtime writes.
- No Discuss, unified inbox, unread center or external channel ingestion.
- No deployment or user acceptance.

## Audit environment

- Odoo image version: `17.0-20260630`
- Runtime source: `sc-local-dev-odoo-1:/usr/lib/python3/dist-packages/odoo`
- Docker process: single Werkzeug server on port `8069`
- Evented port `8072`: closed
- Contract V2 channel: `runtimeContract.collaboration`

Relevant source hashes:

| File | SHA-256 |
| --- | --- |
| `addons/bus/controllers/websocket.py` | `50a578928c5f4b0f1f8f9935d4e7fb9890f6eb32d642fe02310e0bec024d16f4` |
| `addons/bus/models/bus.py` | `b1d4fde0bcdfc209d066b77480040d13799dc2a71c0a55bad9698f1f0cf79a2e` |
| `addons/bus/models/ir_websocket.py` | `fd792977f168c13dc399790ff4682e6ec5ed0f2973287894fa65942e2f6db856` |
| `addons/bus/static/src/services/bus_service.js` | `2a5b9b809fdcf84f7d310ada1f200bb198324b8b02b5df25d35b4b1195f4714e` |
| `addons/bus/static/src/workers/websocket_worker.js` | `a39787fbfd10f28ba40ccc0ba319c2d97839a6c1987cda2967bbdbf4a3d8e22d` |
| `addons/mail/models/mail_thread.py` | `b8202431cf7febfec7cffa25588b83c7757e693205c054b5575bf532dd31e604` |
| `addons/mail/models/mail_message.py` | `0a6727298056ccd169733d19fb9072908517704a9b11697579db7336cc004bac` |

## Findings

### 1. Odoo Bus is the correct transport and storage foundation

`bus.bus` stores a channel and a JSON message. `_sendone()` queues the row in
the transaction precommit and emits PostgreSQL `NOTIFY imbus` only after commit.
A rolled-back business transaction therefore does not produce a realtime event.

Mail uses the same Bus for collaboration events:

- `mail.message/inbox` is sent to each recipient partner channel by
  `_notify_thread_by_inbox()`.
- `mail.record/insert` carries message, attachment, link-preview and related
  model updates.
- `mail.activity/updated`, `mail.message/notification_update`,
  `mail.message/delete` and `ir.attachment/delete` cover the other relevant
  collaboration mutations.

The audit does not justify a second notification table, message store or
WebSocket service.

### 2. The native browser transport is a versioned Odoo WebSocket

Odoo exposes:

- `/websocket`: HTTP upgrade endpoint with `auth="public"` and `websocket=True`
- `/bus/websocket_worker_bundle`: the matching worker bundle
- `/websocket/health`: unauthenticated health endpoint

The installed Odoo worker version is `17.0-3`. The native client uses a
SharedWorker where available, a normal Worker as fallback, multi-tab leadership
through `localStorage`, exponential reconnect with jitter, keep-alive ping/pong,
and a persisted last notification ID.

The WebSocket session is authenticated from the Odoo `session_id` cookie. On
session expiry the server closes with code `4001`; expired sessions are not
re-authorized from a JWT.

### 3. Current Vue authentication is not directly compatible

The custom login path authenticates credentials and returns a JWT. It does not
set an authenticated Odoo session cookie. The shared API client explicitly uses
`credentials: 'omit'` and sends the JWT in `Authorization: Bearer`.

Browser WebSocket APIs cannot set an `Authorization` header. Passing the JWT in
the URL or a WebSocket subprotocol would expose it to logs, proxies, browser
history or intermediaries and is rejected.

Therefore the current Vue client cannot safely open the native authenticated
`/websocket` endpoint as-is.

### 4. Current local runtime cannot serve Odoo WebSocket at all

The persistent local Odoo container is running one Werkzeug process on `8069`.
The configured gevent/evented port `8072` is closed. Nginx already upgrades
`/websocket`, but there is no evented Odoo listener behind that route.

Enabling and routing an evented listener is a runtime prerequisite. It must not
be hidden inside a frontend PR or implemented by manually assembling a separate
service.

### 5. Client-supplied channel names are not record authorization

The base `ir.websocket._build_bus_channel_list()` always adds `broadcast` and the
authenticated user's partner channel. Mail additionally handles its own Discuss
channels and member channels.

Business chatter notifications are normally targeted to the recipient partner
channel. A client must not send arbitrary model/res_id channel strings and rely
on the transport to authorize them. Any future record-scoped bridge must perform
the same Odoo record ACL, record rule, company and company-project scope checks
as the business page before returning an event.

### 6. Bus events are transient and are not the timeline authority

The Bus GC removes rows older than approximately 100 seconds. A first poll only
returns notifications from the last 50 seconds. The WebSocket additionally
keeps a short in-memory history to handle out-of-order committed transaction
IDs.

Consequences:

- Reconnect may miss events beyond the retention window.
- A Bus event cannot replace `chatter.timeline`.
- The frontend must treat an event only as a refresh signal and re-read the
  authoritative timeline.
- Offline users cannot recover missed events from `bus.bus`.

## Options considered

| Option | Result | Reason |
| --- | --- | --- |
| Vue opens `/websocket` with JWT in query/subprotocol | rejected | leaks credentials and is not an Odoo-supported auth contract |
| Vue opens `/websocket` with current `credentials: omit` | rejected | connection is public and receives no authenticated partner channel |
| Add a second WebSocket/message store | rejected | duplicates Odoo Bus and notification authority |
| JWT-authenticated HTTP poll of the user's partner channel | viable fallback | reuses `bus.bus._poll`, but is near-realtime, not push, and adds request load |
| Same-origin JWT-to-Odoo-session handoff, then native WebSocket | preferred for true realtime | reuses native worker, multi-tab, reconnect and channel authorization; requires explicit session security design |

## Recommended implementation boundary

True native realtime requires two independent prerequisites before frontend
work:

1. **P4 runtime prerequisite**
   - run an Odoo evented listener in the governed runtime;
   - route `/websocket` to that listener;
   - prove handshake, disconnect, restart and proxy timeout behavior.
2. **P0 authentication prerequisite**
   - issue a narrowly scoped same-origin Odoo session after JWT
     authentication;
   - never place the JWT in a URL or browser-visible subprotocol;
   - clear the realtime session on logout, token revocation, user switch and
     company switch;
   - fail closed when the namespace, database or principal cannot be proven
     identical.

After those prerequisites, the first product slice should be limited to:

- subscribe only through the authenticated partner channel;
- consume `mail.message/inbox`, `mail.record/insert`,
  `mail.activity/updated`, `mail.message/notification_update` and matching
  delete events;
- refresh `chatter.timeline` only when the event resolves to the active
  model/res_id;
- never insert a Bus payload directly as a timeline fact;
- reconnect by refetching the authoritative timeline rather than replaying the
  transient Bus history;
- expose no Discuss, inbox, unread-center or cross-record message behavior in
  this first slice.

If evented runtime cannot be made a governed prerequisite immediately, the only
acceptable interim is a JWT-authenticated Odoo Bus poll adapter over the
current user's partner channel. It must be explicitly declared as degraded
near-realtime mode in the contract; it must not be presented as WebSocket
delivery.

## Status

Audit complete. No product code, schema, data or runtime configuration was
modified.

The realtime implementation is blocked from direct native WebSocket use until
the evented runtime and scoped session handoff are separately approved and
implemented. The next product batch should not start with a Vue socket adapter
against the current runtime.
