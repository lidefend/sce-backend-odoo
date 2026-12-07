# P1 Core / Scene Ownership Closure 01

## Batch identity

- Goal: `P1-CORE-SCENE-OWNERSHIP-CLOSURE-01-20261207`
- Branch: `fix/scene-business-fact-projection-20261207`
- Baseline HEAD: `5f0afba994b6ce26c277ddf6350abe2e88651091`
- Mode: read-only source audit
- Product code changed: no

## Purpose

Determine which files, models, data records, permission groups and runtime
dependencies are produced by the construction industry capability module and
which belong to the Scene product layer before any physical migration.

## Target decision

```text
smart_construction_scene
  -> smart_construction_core
  -> smart_core
```

- `smart_construction_core` owns construction business facts and native
  capability expression.
- `smart_construction_scene` owns product organization, user-facing business
  capabilities, product roles, menu publication and Scene composition.
- `smart_core` owns generic runtime mechanisms.

Product capability groups must eventually compose native execution groups through
`implied_ids`; native Action/ACL ownership remains in the capability module.

## Audit artifacts

- `docs/audit/p1_core_scene_ownership_closure_01/README.md`
- `file_ownership_matrix.csv`
- `model_ownership_matrix.csv`
- `data_ownership_matrix.csv`
- `dependency_matrix.csv`
- `permission_group_ownership_matrix.csv`
- `findings.csv`
- `summary.json`

## State

- Audit execution: complete.
- Audit run: `completed`.
- Product migration: permanently frozen by `ARCH-DECISION-012`.
- Mainline integration: not started.
- Deployment: not applicable.
- User acceptance: not applicable.

The audit disposition is recorded in:

- `docs/audit/p1_core_scene_ownership_closure_01/DISPOSITION.md`
- `docs/audit/p1_core_scene_ownership_closure_01/disposition_matrix.csv`
- `docs/architecture/core_scene_product_structure_freeze_v1.md`

Core remains the complete construction industry product. Scene remains the
Scene runtime access and extension adapter. The next work returns to the
user-visible business workflow; no module migration batch is planned.
