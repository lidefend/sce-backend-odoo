# Mainline scheduled CI long-chain repair, batch 3 (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `a13d670bf1d977a3c4e6c6ae11c54b99f3abc2cd`
- Parent scheduled repair PR: #1096
- Failed operator full audit: `46746715242` family, professional run
  `46746740622`

## Responsibility declaration

- Formal Product Layer: P4
- Layer Target: contract projection cache test fixture
- Module: `addons/smart_core/tests`
- Standard vs User-Specific: repository delivery mechanism

The production contract/cache behavior is correct. The existing unit test fake
cache exposes only read APIs and uses the retired source identity. Three tests
therefore error before testing their intended assertions.

## Observed root failure

`verify.node_component_capabilities.unit` errors in:

- `test_legacy_hot_cache_no_reassembly_or_trim`
- `test_cached_pretrim_component_checked_per_request`
- `test_old_snapshot_reassembly_still_requires_capabilities`

The fake cache has no `put`, and its fixture source type is `ui.contract` while
the current non-native-form request resolves `native_surface_projection`.

## Local verification

All evidence is bound to baseline/current dirty candidate
`a13d670bf1d977a3c4e6c6ae11c54b99f3abc2cd`.

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| `verify.node_component_capabilities.unit` | PASS, 17 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-03-20261202/node-component-capabilities.log` |
| `verify.unified_page_contract.v2.professional_backend` | PASS, 353 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-03-20261202/professional-backend-contract.log` |
| `verify.ci.scheduled_gates` | PASS, 130 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-03-20261202/scheduled-gates.log` |
| `ci.local.iteration` | PASS, 3 required targets | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-03-20261202/local-iteration.log` |
| `ci.delivery.freeze.prepare` | PASS; no generated diff | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-03-20261202/freeze-prepare.log` |

All three registered run checks are reusable with unchanged inputs and original
log hashes.

## Current state

- Batch: `verification_pending` until freeze, clean commit and exact-head PR CI.
- Mainline: `not_run`.
- Scheduled release: `not_run`; the prior exact-main full audit failed and is
  historical input.
- Deployment/user acceptance: not applicable.
