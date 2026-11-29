# Collaboration realtime Bus poll 01

## Scope

- Baseline: `76293c2a7627448efefe461fa6d60b5fd0c3cf69`
- Branch: `feature/collaboration-realtime-bus-poll-20261130`
- Formal Product Layer: P0
- Layer Target: shared JWT request identity, Odoo `bus.bus`, Contract V2 and Vue collaboration runtime
- Modules: `smart_core`, `smart_construction_core`, `frontend`

## Objective

Deliver a bounded near-realtime collaboration adapter without creating an Odoo
session, WebSocket runtime or second notification store.

Every request uses the existing JWT request context, which revalidates the
namespace, database, current company set, current role set, token version and
expiry. The handler reads only the authenticated user's partner channel. Bus
events trigger an authoritative `chatter.timeline` reread and never become
timeline facts themselves.

## Gate responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | Git identity check | Baseline is current `main`. |
| owning module baseline coverage | required | smart_core and smart_construction_core module baselines | This batch changes a P0 handler and tests. |
| existing affected test families | required | timeline, contract and frontend collaboration targets | Shared collaboration behavior changes. |
| focused changed tests | required | `verify.smart_core.chatter_events_poll.unit` | New poll boundary needs positive and negative proof. |
| contract/schema/consumer | required | schema, assembler and runtime-policy targets | Contract V2 gains a strict declared poll runtime. |
| frontend lint/type/build | required | affected frontend lane through `ci.local.iteration` | Shared Vue runtime changes. |
| runtime/browser journey | deferred to selected integration evidence | affected collaboration target / exact-head remote CI | Verify contract and model behavior locally; the user-visible journey is selected after integration inputs are frozen. |
| remote required gates | required | exact-head PR checks | No local result substitutes for integration. |

## Protocol

Contract V2 declares:

- mode `poll`;
- intent `chatter.events.poll`;
- the polling interval and initial cursor;
- hidden-page pause policy;
- signal kind `timeline_refresh`.

The server returns only a cursor and record-scoped invalidation signals. It
accepts no channel, model, record or authorization input from the client.
Unresolved native events advance the cursor but do not produce a record signal.
This avoids guessing record ownership or refreshing unrelated business pages.

## Validation evidence

| Layer | Entry | Result |
| --- | --- | --- |
| Backend boundary | `make verify.smart_core.chatter_events_poll.unit` | PASS, 10 tests |
| Backend regression | `make verify.smart_core.chatter_timeline.unit` | PASS, 22 tests |
| Contract schema | `make verify.unified_page_contract.v2.schema` | PASS, 9 tests |
| Contract assembler | `make verify.unified_page_contract.v2.assembler` | PASS, 5 tests |
| Contract runtime | `make verify.frontend.contract_v2_runtime_policy.unit` | PASS |
| Frontend collaboration | `COLLABORATION_MESSAGE_BROWSER=1 make verify.frontend.professional_collaboration.unit` | PASS, 41 tests; Chromium checks=17, console errors=0, network requests=0 |
| Real ORM | `make verify.changed_tests.orm` | PASS, 11 tests |
| Local affected lane | `make ci.local.iteration` | PASS, 42 targets, 994 tests, 9 static checks |
| Generated evidence | `make ci.delivery.freeze.prepare` | PASS |

The real ORM case proves that a comment posted to an inbox recipient creates a
native Bus event on that recipient's partner channel. The recipient receives the
`project.task` invalidation signal, a repeated poll at the returned cursor does
not replay it, and another project user plus a cross-company user receive no
signal for that record.

## Exclusions

- WebSocket and evented Odoo runtime
- Odoo session or cookie handoff
- Discuss and unified notification center
- external channel ingestion
- database schema, persistent data migration or deployment

## Rollback

Revert the poll handler, Contract V2 declaration, Vue consumer and tests
together. No persisted data is changed.
