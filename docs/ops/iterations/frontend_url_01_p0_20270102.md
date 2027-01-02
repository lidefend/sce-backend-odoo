# FRONTEND-URL-01 P0 — Grouped-window URL identity omission

## Batch identity

- Branch: `feature/frontend-url-01-p0-20270102`
- Baseline: `d3e546c2ff5e16ff5469e66245954582537df390`
- Formal Product Layer: P0 platform kernel product
- Layer Target: frontend browser route-state runtime
- Module: `frontend/apps/web`
- Standard vs User-Specific: platform standard

## Boundary

The batch changes only how the existing grouped-window consistency identities are
projected into browser URLs. The backend identity generator, grouped pagination
response, Contract V2, scene identity and route authority remain authoritative and
unchanged.

This batch does not include FRONTEND-URL-01 P1 query classification, P2 friendly
scene addresses, P3 browser navigation suites or P4 full-system acceptance.

## Behavior

- A grouped list at window offset zero omits `group_fp`, `group_wid`, `group_wdg`
  and `group_wik`.
- A later grouped window synchronizes the response identities into the URL.
- Returning to window zero clears all four identities.
- A mismatched identity on a later window resets to a legal first window without
  retaining the stale identities.

## Verification

The batch reuses the existing route runtime smoke, grouped-row runtime guard,
grouped-pagination semantic guard, source lint and strict frontend typecheck.

All five registered targeted checks are non-zero and pass on the final source:

- `make verify.action_view_runtime_smoke.behavior` — 3/3 smoke scripts passed.
- `make verify.frontend.grouped_rows_runtime.guard` — passed.
- `make verify.frontend.grouped_pagination_semantic.guard` — passed.
- `make verify.frontend.lint.src` — 0 errors; only six pre-existing warnings in unrelated Vue files.
- `make verify.frontend.typecheck.strict` — passed.

The repository commit hook refreshed the generated component-driver inventory to
include the added route-state smoke coverage; no product fact or runtime behavior
was introduced by that generated update.

The final route smoke covers the first window, later window, return to the first
window, list-query pagination reset, no-group legacy identity cleanup and mismatched
later-window reset paths.

The unified `ci.local.iteration` attempted to expand this small frontend batch
because run metadata and the newly recorded verification-tool pitfall are shared
governance inputs. That expanded run selected 22 cross-layer targets and was
interrupted; it is not recorded as a pass and is not required evidence for this
bounded P0 change.

## Current state

Implementation and exact local verification are complete. Mainline integration,
deployment and user acceptance have not been performed.
