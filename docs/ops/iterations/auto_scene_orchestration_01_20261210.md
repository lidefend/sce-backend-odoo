# AUTO-SCENE-ORCHESTRATION-01

## Scope

P0 platform mechanism research and implementation for evidence-backed native
capability discovery, relation-graph derivation and scene composition.

Baseline: `origin/main@967618442bda0cc2bfb6fefb102c14fb225742b6`.

Branch: `audit/auto-scene-orchestration-01`.

## Formal Layer Declaration

- Formal Product Layer: P0 platform kernel.
- Layer Target: `smart_core` discovery/composition mechanism, with
  `smart_scene` provider boundaries and Contract V2 as the delivery contract.
- Module: `smart_core`, `smart_scene`, `smart_construction_core`,
  `smart_construction_scene`.
- Standard vs User-Specific: platform standard mechanism.
- Why Here: native fact discovery and generic Scene inference are platform
  mechanisms, not industry page content or frontend inference.
- Why Not Elsewhere: `scene_provider_registry` only resolves explicit content
  providers; frontend cannot infer capability identity; P1 cannot own the
  generic graph or compiler.
- Blast Radius: native capability inventory, relation graph, scene identity,
  Contract V2 projection and scene invalidation.

## Exclusions

- No new per-scene static mapping table.
- No database write, module upgrade or deployment.
- No ACL/group/record-rule change.
- No restoration of the SC-CLOSE-02 removed Composite page generator.
- No claim that A01/A02 completes A03-A06.

## Progress

- Worktree created from merged main through `make workspace.worktree.create`.
- Previous platform-administrator audit run marked completed and **PR #1200**
  recorded at merge commit `967618442bda0cc2bfb6fefb102c14fb225742b6`.
- A01 source-fact inventory completed.
- A02 relationship evidence and composition rules completed at design level.
- Current static mapping liabilities identified:
  - `CAPABILITY_ENTRY_SCENE_MAP`: 52 entries;
  - `CAPABILITY_ENTRY_NATIVE_TARGETS`: 41 entries;
  - `EXECUTION_SOURCE_SCENE_MAP`: 3 entries with a silent `projects.list`
    fallback.
- Current `product_menu_source` resolves 11 centers and 97 level-two entries.
- Five first acceptance domains selected from stable product centers.
- Added the first pure P0 A01/A02 implementation slice:
  `addons/smart_core/delivery/native_capability_graph.py`.
- The slice normalizes model/field/action/view/menu/scene-claim facts, builds
  atomic candidates, constructs a proof-bearing relationship graph, and
  resolves only unique canonical scene claims.
- Missing inverse fields are downgraded and diagnosed; unknown capabilities
  return `NO_PROVABLE_SCENE_CLAIM` instead of falling back to `projects.list`.
- Added `verify.auto_scene.native_graph.unit` with 9 synthetic-fact tests.
- Added a dedicated path-ownership category for the pure mechanism slice so
  this dormant graph module does not masquerade as runtime behavior.

## Next exact step

The pure A01/A02 graph is implemented and validated. Next add an installed-registry collector
adapter that produces the normalized snapshot from current Odoo facts, then
compare its output to the existing native-action/model/view inventories before
wiring any Scene inference. The first slice does not publish or execute scenes.

## Validation plan

| Layer | Entry | Status |
| --- | --- | --- |
| L0 identity | exact main, clean worktree, explicit scope | passed during initialization |
| L1 docs/ledger | `verify.agent.ledger.unit`, `verify.docs.*` | passed |
| L1 compiler baseline | `verify.scene.shell_compiler.unit` | passed, 24 tests |
| A01/A02 pure graph | `verify.auto_scene.native_graph.unit` | passed, 9 tests |
| Path ownership | `verify.ci.path_ownership.unit` | passed, 32 tests |
| Coverage registry | `verify.test.coverage.registry` | passed, 21 tests |
| Affected iteration | `make ci.local.iteration` | passed; product fact closure ORM 1 test |
| Remote integration | exact-head required PR CI | pending |
| Runtime/database | excluded in A01/A02 source baseline; later isolated binding required | not_run |

## Evidence

- `docs/audit/auto-scene-orchestration-01/auto_scene_a01_a02_baseline.json`
- `docs/architecture/auto_scene_orchestration_01.md`
