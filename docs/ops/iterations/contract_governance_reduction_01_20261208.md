# Contract governance reduction 01

## Identity and boundary

- Baseline: `931c0b08d065554192223f156aa1e15d2e85bd96`
- Branch: `fix/contract-governance-reduction-01-20261208`
- Formal product layer: P0
- Module: `smart_core`, `frontend`
- Scope: capability group member projection, user navigation boundary, release gate diagnostics

## Exclusions

- No authorization or business rule change
- No Scene engine or Route Authority redesign
- No persistent database migration or deployment

## Current state

Implementation started from the reviewed CG-01 through CG-06 audit package in PR #1172.

## Pre-iteration gate responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | `931c0b08...` / `fix/contract-governance-reduction-01-20261208` | All writes remain on the reviewed baseline. |
| affected existing test families | required | `verify.backend.navigation_delivery.unit` | Navigation compiler, Scene shell, capability catalog and startup payload families own the changed behavior. |
| focused changed tests | required | `test_system_init_payload_builder_semantics.py` | Adds capability projection, scenario mirror, release summary and input-immutability assertions. |
| contract/schema consumer | required | `verify.p0.user_navigation_preview.unit`, `verify.p0.user_navigation_preview.orm` | The release summary source is shared by system.init production and runtime preview consumption. |
| frontend typecheck | required | `verify.frontend.typecheck.strict` | The startup capability group member shape is narrowed in the shared schema package. |
| owning-module baseline | deferred_remote | exact-head required PR CI | Repository policy defers the full owning-module baseline to remote integration for ordinary P0 iterations. |
| governed runtime sample | required | isolated clean Odoo shell | Reproduce the same administrator request and compare the full startup response before/after. |
| browser journey | excluded | not applicable | No intentional UI behavior or route change; the frontend does not consume the removed duplicate carriers. |
| remote required gates | required | exact-head PR CI | Local tests cannot establish PR integration. |
| scheduled release | excluded | not applicable | This reduction does not claim mainline release qualification. |

## Impact and reuse

- Changed inputs: final `system.init` user-response projection, capability-group schema type,
  focused pure tests, release-preview consumer test and both local and remote affected
  selection mappings.
- Preserved authorities: license filtering, platform-duty merge, Scene compilation,
  released navigation snapshot and Route Authority.
- Reuse after the first mutation is limited to unaffected inputs; all registered
  local targets were re-executed or invalidated consistently on the final candidate.

## Validation

| Check | Status | Evidence |
| --- | --- | --- |
| startup payload semantics | passed, 31 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/navigation_delivery.log` |
| navigation delivery family | passed, 220 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/navigation_delivery.log` |
| capability catalog family | passed, 28 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/capability_catalog.log` |
| release preview unit family | passed, 24 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/release_preview.log` |
| release preview ORM family | passed, 7 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/release_preview_orm.log` |
| frontend navigation consumer | passed, 282 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/frontend_consumer.log` |
| frontend strict typecheck | passed, exit 0 | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/frontend_typecheck.log` |
| affected local selector | passed | `test_startup_release_summary_selects_producer_and_preview_consumers` |
| remote precise selection | passed, 231 tests | `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/precise_selection.log` |
| exact backend plan replay | passed | The plan selected the `TestReleaseRuntimeUserPreview` ORM class and the two affected Python test files; no unmapped runtime inputs remained. |
| `ci.local.iteration` | partially passed; runtime preview not_run | Static, contract, ORM and frontend targets passed before the local demo identity blocker. Remaining sibling targets also passed in `.runtime/agent-runs/CONTRACT-REDUCTION-01-20261208/logs/ci.local.remaining-targets.log`. |
| runtime user preview | not_run + environment/migration authority | `sc_dev_demo` is behind the current schema and its upgrade stopped at the declared explicit identity-fact migration boundary. No migration was bypassed. |

## Real initialization evidence

The existing `sc_clean` database was stale (`sc_product_policy.role_catalog` missing).
The registered disposable `local.clean` profile was therefore rebuilt with
`LOCAL_CLEAN_MODULES=smart_construction_bundle` and the exact confirmation phrase.
The current worktree source was mounted, and `SystemInitHandler.run` was called through
the governed Odoo shell as active `base.user_admin` with the same request parameters used
by the audit sample.

- Rebuild log: `.runtime/contract-reduction-01/local-clean-rebuild.log`
- Current response: `.runtime/contract-reduction-01/system-init-after.compact.json`
- Compact size: 295,641 bytes with trailing newline; 295,640 canonical bytes
- SHA-256: `279a40e4ade15cf2f7e046bceb856d68b125859758dc68609ee7b841d453f860`
- Top-level data fields: 28, unchanged
- Capability groups/members: 5 groups, 46 members; every member is `{key, group_sequence}`
- Scenario Surface: `tree.centers` retained; `nav` removed
- Release preview summary: all nine consumed fields retained
- Edition diagnostic: compact reference only

For a same-database before/after comparison, the pre-projection response was reconstructed
from the same response's authoritative global capabilities, final navigation, and the
database release gate loaded by the production `_load_platform_release_gate` path:

- Before reconstruction: 464,721 canonical bytes
- After projection: 295,640 canonical bytes
- Reduction: 169,081 bytes, 36.38%
- Capability groups: 34,234 -> 3,694 bytes
- Scenario nav mirror: 7,004 -> absent
- Full release gate: 65,969 -> 258 bytes in `nav_meta` plus 150-byte edition reference
- Raw metrics: `.runtime/contract-reduction-01/reduction-metrics.json`

## Environment and recovery

- `local.clean` project `sc-local-clean/sc_clean` was rebuilt as a disposable rehearsal;
  its previous volumes were removed through the governed confirmation path.
- `local.dev` containers now mount this worktree and are healthy. Its database upgrade
  was refused by the product's explicit identity-fact migration gate and rolled back;
  no owner authorization was assumed for that migration.
- No deployment, release snapshot refresh or business-data migration was performed.

## Next boundary

Commit and publish the focused P0 candidate as a PR. Local results do not establish
exact-head PR integration; independent review and required remote CI remain pending.
