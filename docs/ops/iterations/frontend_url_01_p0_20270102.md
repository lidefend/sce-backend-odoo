# FRONTEND-URL-01 — Browser URL state governance

## Batch identity

- Branch: `feature/frontend-url-01-p0-20270102`
- Mainline base: `a87dab60b745d75b079148c33595eb0ba64a56fd`
- Formal Product Layer: P0 platform kernel product
- Layer Target: frontend browser route-state classification, navigation carry and grouped collection pagination
- Module: `frontend/apps/web`
- Standard vs User-Specific: platform standard

## Boundary

The batch keeps the existing backend grouped-window identities, grouped pagination
response, Contract V2, scene identity and route authority authoritative. The
frontend owns only how browser URL state is classified, retained and projected.

FRONTEND-URL-01 P2 friendly scene addresses remain excluded because an alias must
be published by backend Route Authority. No backend contract, authorization or
company-scope decision is introduced by this batch.

## Behavior

- A grouped list at window offset zero omits `group_fp`, `group_wid`, `group_wdg`
  and `group_wik`.
- A later grouped window synchronizes the response identities into the URL.
- Returning to window zero clears all four identities.
- A mismatched identity on a later window resets to a legal first window without
  retaining the stale identities.
- `routeStateTaxonomy.ts` is the single ownership table for route state category,
  activity persistence, cross-scene/cross-model carry and context invalidation.
- Same-page route patches retain declared record identity. Cross-scene targets do
  not infer record identity, browsing positions or grouped-window identities.
- Authorization facts, unknown parameters and temporary panel/focus state are
  excluded from classified URL projection. Business-config panel, tab and scroll
  restoration uses per-history-entry state rather than URL parameters.
- Vue Router memory-history regression covers first/later grouped windows,
  back/forward, copied link/new-tab restoration, cross-scene filtering,
  cross-model carry and same-page record editing.

## Verification

The batch reuses existing route, page-identity, grouped-pagination and route
authority verification entries plus source lint and strict frontend typecheck.

The registered targeted checks are non-zero and pass on the final source:

- `make verify.action_view_runtime_smoke.behavior` — 3/3 smoke scripts passed.
- `make verify.frontend.grouped_rows_runtime.guard` — passed.
- `make verify.frontend.grouped_pagination_semantic.guard` — passed.
- `make verify.frontend.route_query.unit` — 2/2 Node tests passed.
- `make verify.frontend.page_identity` — page identity smoke/lifecycle/guard passed.
- `make verify.nav.pro01r.route_authority.unit` — route authority and configuration return cases passed.
- `make verify.frontend.lint.src` — 0 errors; only six pre-existing warnings in unrelated Vue files.
- `make verify.frontend.typecheck.strict` — passed.

The repository commit hook refreshed generated complexity and frontend inventory
reports to reflect the added coverage; those reports introduce no product facts.

The unified `ci.local.iteration` previously expanded due shared run/governance
metadata and was interrupted. It is not recorded as a pass; verification for this
batch remains the affected registered targets above.

## Current state

The frontend implementation and exact local verification are complete. PR #1605
contains the P0 and P1/pure-navigation work and remains subject to exact-head
remote CI. Real installed Chromium journeys, P2 aliases, deployment and user
acceptance have not been performed.
