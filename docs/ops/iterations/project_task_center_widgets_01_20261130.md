# Project task-center native widget Contract V2 repair

## Scope

- Baseline main: `afd7720d11509cd2184c5f7a54d5099202ba8272`
- Branch: `fix/project-task-center-widgets-20261130`
- Formal Product Layer: P0 platform kernel product
- Layer Target: Contract V2 native widget classification and generated semantic registries
- Module: `smart_core`, `frontend`

## Current evidence

The canonical `pm1` entry `/s/task.center` is authorized and requests action
358. Its contract is rejected by the strict frontend schema because these
explicit Odoo widgets are absent from the shared native-widget registry:

```text
name_with_subtask_count
priority
remaining_days
```

The resulting field descriptors are therefore
`FIELD_DESCRIPTOR_WIDGET_UNKNOWN`, and four native layout widgets publish the
unsupported fail-closed status instead of an explicit generic fallback.

This is not a scenario-enablement failure. The `BUSINESS_SCENARIO_CONFIGURATION_MISSING`
legacy menu rows are a separate non-canonical surface; the product route is
`task.center`.

## Validation responsibility

| Gate | State | Reason |
| --- | --- | --- |
| exact base/head identity | required | Bind the repair to merged main and the exact candidate. |
| semantic registry lint | required | Registry and generated carriers must remain sync. |
| native widget provenance | required | Prove declared fallback classification and retain unknown-widget rejection. |
| frontend strict decode | required | Prove `task.center` no longer publishes unknown widget types. |
| frontend typecheck | required | Generated TypeScript carrier changes. |
| affected browser journey | required | Verify canonical task-center entry and task opening. |
| owning module baseline | deferred_remote | Exact-head PR CI owns module integration coverage. |
| scheduled release | excluded | No release qualification is requested. |

## Exclusions

- project task scenario enablement
- task workflow or permission semantics
- database schema or data migration
- production deployment

## Implemented correction

- `name_with_subtask_count`, `priority` and `remaining_days` are explicit
  generic visual fallbacks in the shared native-widget registry.
- Backend and frontend generated semantic registries are synchronized.
- Generic many2many list columns now receive backend-owned `id/label` display
  values; `many2many_binary` remains outside the relation collection display
  path.
- The assembled-contract cache identity is re-pinned to `v146`.

## Verification

| Check | Result |
| --- | --- |
| Semantic registry lint | passed |
| Native widget provenance | passed, 9 tests |
| Frontend native widget provenance | passed |
| API list boundary suite | passed, 41 tests |
| Affected `ci.local.iteration` | passed, 25 targets, 906 tests, 0 unmapped paths |
| Canonical `/s/task.center` | passed, 156 tasks rendered |
| `project.task/156` open from task center | passed, draft state, no contract error |
| `user_ids` display projection | passed, authoritative labels rendered |

## Separate action-only scene finding

Task 156 opens from `task.center`, but its submit action is still rejected with
`ACTION_CONTRACT_AUTHORITY_MISSING`. The observed request contains
`action_id=358`, but no `menu_id`, `relation_origin` or `work_item_origin`.
This is an action-only scene provenance issue, separate from native widget
classification and list data projection. It is not changed in this batch.
