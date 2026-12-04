# Daily Entry Cookie Verifier 01

## Batch identity

- Goal: `DAILY-ENTRY-COOKIE-VERIFIER-01-20261205`
- Branch: `fix/daily-entry-cookie-verifier-20261205`
- Baseline: `91a050c400593eaeb3180c899c9f39adecd5b514`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: rendered nginx cookie-scope verification
- Module: `daily_runtime_ops`
- Standard vs User-Specific: platform delivery verification mechanism
- Why Here: the verifier owns whether the rendered entry config applies the cookie rewrite once
- Why Not Elsewhere: changing nginx behavior would alter deployment semantics, while the observed HTTP behavior already passes
- Blast Radius: one rendered-config predicate, focused tests, affected-check routing and this batch record

## Defect

The verifier required the obsolete map key
`map $sc_entry_platform_strip $sc_proxy_cookie_path`, but the shipped template
and deployed config correctly use
`map $sc_entry_cookie_scope $sc_proxy_cookie_path`.

The live verification simultaneously observed:

- tenant login cookie Path `/t/demo/`;
- platform login cookie Path `/platform-admin/`;
- no double rewrite.

The `91a050c` release failed only on the stale source inspection after bundle
sync, frontend build, duty refresh/upgrade, published-face convergence and all
runtime identity checks had passed.

## Required behavior

The verifier accepts the map keyed by `$sc_entry_cookie_scope`, requires the
mapped `proxy_cookie_path`, and rejects both the obsolete key and a second
`proxy_cookie_path / $sc_entry_cookie_path` rewrite. A source change to the
verifier must select `verify.daily.runtime.entry`.

## Exclusions

- No nginx template or runtime behavior change.
- No frontend, contract, permission or business semantics change.
- Local validation performs no runtime write.

## State boundaries

- Batch: affected local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Deployment: `91a050c` bundle and data/UI runtime are deployed; final entry verification remains blocked on this verifier correction
- User acceptance: not started

## Rollback

Revert the verifier predicate and tests. The stale verifier will continue to
reject a rendered face whose live cookie behavior is correct.

## Local evidence

- `verify.daily.runtime.entry`: 34 tests passed.
- `verify.frontend.dev.incremental.unit`: 359 tests passed.
- `make ci.local.iteration`: 7 required targets and 617 observed tests passed
  on the dirty candidate.
- Live read-only verification against the already deployed `91a050c` runtime:
  PASS, including both serving and platform rendered-config cookie checks.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T184715Z-2004128-826353795/receipt.json`.
- Live report:
  `.runtime/final-acceptance/daily-deployed/entry-verify-cookie-verifier-fix.json`.
