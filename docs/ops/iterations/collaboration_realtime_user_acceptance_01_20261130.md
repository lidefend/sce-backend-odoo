# Collaboration realtime user acceptance 01

## Scope

- Baseline main: `2b60260e661f8ae60b99a9a4ceb39dae2916141d`
- Branch: `feature/collaboration-realtime-user-acceptance-20261130`
- Formal Product Layer: P0 frontend contract consumer with P4 acceptance evidence
- Layer Target: shared collaboration recipient search and governed local.dev journey
- Module: `frontend`, `smart_core` contract runtime consumed through HTTP
- Runtime: registered local.dev `sc-local-dev` / `sc_dev_demo` / `18081`

## Objective

Validate the merged realtime collaboration poll through the product UI and HTTP
contracts with real users. A comment sent by one user must reach another
authorized user without manual refresh, while the browser continues to obtain
business facts only from the authoritative `chatter.timeline`.

## Required scenarios

1. Both users open the same business record.
2. The sender posts a uniquely identified comment through the shared composer.
3. The recipient receives a poll signal and the matching timeline reloads.
4. A page showing another record does not reload its timeline for that signal.
5. A hidden page pauses polling and resumes it when visible again.
6. Leaving the form route stops its poll loop.
7. A short sustained observation keeps the declared interval and produces no
   console, page or unauthorized request errors.

## Real-user finding and fix

The first complete two-user journey exposed a shared frontend defect:

```text
collaboration.users.search("李慧敏") returned the correct user,
but the composer retained the complete initial 20-user page ahead of the
search result and exposed only the first six candidates.
```

The search API and backend permission boundary were correct. The defect was in
the frontend consumer's candidate merge. The runtime now:

- retains an old candidate only when that user is already selected;
- places current search results into the candidate set;
- does not let stale unselected users displace the authoritative search result.

Regression coverage lives in `professional_collaboration_model_test.ts` and the
collaboration guard, including a negative case that restores the former
`Map`-based stale-candidate merge.

## Latest acceptance evidence

The post-fix governed journey passed with real users `pm1` and `ct1` against
`project.project/1`, while `project.project/2` remained the unrelated active
record:

| Observation | Result |
| --- | --- |
| Message visible on matching record | 1 |
| Matching poll signals | 1 |
| Matching timeline rereads | 1 |
| Unrelated timeline rereads | 0 |
| Hidden-window poll requests | 0 |
| Resume poll requests | 1 |
| Sustained poll gaps | `15070 ms`, `15039 ms` |
| Console/page errors in collaboration scope | 0 |
| Collaboration HTTP errors | 0 |

The final incremental journey removed message `2819` and restored recipient notification type to
`email` in its cleanup receipt.

## Remote CI tooling correction

The first exact PR head correctly failed `professional_quality_gate`: path ownership
treated `verify.local.dev.collaboration_realtime.user_journey` as a remote tool
check, but that journey intentionally requires the registered persistent
`local.dev` environment and its `.env.dev`.

This was classified as a `validation_tool_defect`. Path ownership now supports:

- remote-safe `tool_checks`, executed by exact-head PR quality gates;
- `local_runtime_checks`, selected by local incremental validation only;
- a negative unit proving the runtime journey never enters remote `tool_checks`.

The remote-safe tooling test validates the runner, fixture, cleanup and browser
assertions without requiring a database or local runtime.

## Independent product gap

Each project form also emits an unrelated Contract V2 request:

```text
intent=ui.contract.v2
op=model
model=project.task
view_type=form
render_profile=edit
result=500 INTERNAL_ERROR
```

This is a `project.task` form-contract failure, not a collaboration or realtime
contract failure. It is excluded from this batch and must be handled in a
separate product repair with its own owner, tests and PR.

## Validation

| Layer | Command | State |
| --- | --- | --- |
| Runtime user journey | `make verify.local.dev.collaboration_realtime.user_journey` | passed |
| Collaboration unit/guard/Chromium | `COLLABORATION_MESSAGE_BROWSER=1 make verify.frontend.professional_collaboration.unit` | passed: 43 guard tests, 79 model assertions, 17 Chromium checks |
| Strict frontend typecheck | `make verify.frontend.typecheck.strict` | passed |
| Acceptance tooling | `make verify.collaboration_realtime.user_acceptance.unit` | passed: 6 non-zero tests plus syntax checks |
| Incremental repository gate | `make ci.local.iteration` | passed: 18 affected targets, 244 tests, 7 static checks, 0 unmapped paths |
| Freeze preparation | `make ci.delivery.freeze.prepare` | passed; generated evidence current |
| Exact-head PR CI | protected PR checks | pending publication |

## Current status

Batch verification is `verification_pending` until the corrected candidate is
published and all required remote checks pass on its exact HEAD. Mainline,
deployment and full product-delivery status are unchanged by this batch.

## Exclusions

- WebSocket or evented Odoo runtime
- Discuss and unified inbox
- schema migration or deployment configuration changes
- production or customer data

## Rollback

Remove the uniquely identified acceptance comment and the acceptance tooling.
No schema or production state is changed.
