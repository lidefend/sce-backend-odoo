# Mainline scheduled CI long-chain repair, batch 5 (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `a0928179646c29d650b1bb92fc44acb39ff27bfd`
- Parent scheduled repair PR: #1098
- Failed exact-main operator full audit:
  - `professional_quality_gate.yml`: `46781269378`
  - failing job: `professional_quality_checks` / `143119923842`

## Responsibility declaration

- Formal Product Layer: P0 + P4
- Layer Target: contract-governance sibling module loading
- Standard vs User-Specific: platform mechanism plus repository verification

## Observed independent failure

The exact-main full architecture suite failed while standalone-loading
`addons/smart_core/utils/contract_governance.py`:

```text
contract_governance_field_semantics.py:6
from .native_field_descriptor import project_declared_field_temporal
ImportError: attempted relative import with no known parent package
```

Both registered split guards reproduce the failure locally. The product module
uses a valid package-relative import; the P4 guards execute it under a bare module
name without a package context.

Classification: `validation_tool_defect`.

## Repair

The shared sibling loader will use the real package when available and a synthetic
package path when loaded standalone, so package-relative imports resolve in both
contexts. Product temporal projection behavior is unchanged.

The first full architecture-suite rerun then advanced to a second stale P4 guard:
`ui_contract_v2_responsibility_map_guard` still required the retired
`_resolve_entry_contract` re-entry and `UiContractHandler` envelope path. The
current handler dispatches native form/surface sources directly through
`_handle_contract` and `_dispatch_native_surface_source`; the guard and its
responsibility map now assert that current architecture instead of the retired
chain.

The incremental planner also blocked these two changed paths because they had no
registered target. Both now select `verify.contract.architecture.suite`, with a
unit assertion covering the loader, responsibility guard and map paths.

The exact-head PR static checks then exposed the cache-input obligation of the
loader change: `contract_governance.py` participates in the assembled contract
source digest. The assembled cache is advanced to `v171`, the digest is re-pinned
to `a27f1c70a0c864709968aabf87f4deaaef07a85cd22e9ee26719f0226d191340`,
and the exact loader path now also selects
`verify.unified_page_contract.v2.assembler`.

The P0 source-hash baseline for `ui_contract_v2.py` is re-pinned from
`2ba6f6ea...` to `ec757d1b...` after the cache-version change.

## Local verification

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| registry and field-semantics split guards | PASS | direct terminal run |
| `verify.contract.architecture.suite` | PASS | direct terminal run |
| `verify.frontend.dev.incremental.unit` | PASS, 317 tests | direct terminal run |
| `ci.local.iteration` | PASS, 5 targets, 366 tests | `.runtime/frontend-dev-validation/executions/20261202T011003Z-2369134-911750369/receipt.json` |
| `ci.delivery.freeze.prepare` | PASS | terminal run |
| `ci.local.quick` on the clean frozen HEAD | not_run, required before push | explicit owner request for this failure cluster |

The planner expansion is path-specific: only the shared governance loader and
the current responsibility guard/map select the architecture suite. It does not
route unrelated backend or frontend changes into a full local Quick. This
candidate will run one full Quick because repeated mainline failures justified a
complete local closure before publication; later unaffected iterations retain
reuse and affected-target selection.

## Current state

- Batch: `verification_pending`.
- Mainline for batch 4: integrated at
  `a0928179646c29d650b1bb92fc44acb39ff27bfd`.
- Scheduled release: failed by this independent P4 defect; no release
  qualification is claimed.
- Deployment/user acceptance: not applicable.
