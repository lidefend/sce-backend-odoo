# Project task statusbar many2one Contract V2 repair

## Scope

- Baseline main: `c320c99169add5539d8bdf0043840874bb91944f`
- Branch: `fix/project-task-statusbar-m2o-20261130`
- Formal Product Layer: P0 platform kernel product
- Layer Target: Contract V2 semantic registry and native widget projection
- Module: `smart_core`, `frontend`

## Evidence

The effective `project.task` form view contains:

```text
personal_stage_type_id
field_type = many2one
relation = project.task.type
widget = statusbar
```

The Contract V2 assembler currently fails before delivery:

```text
CONTRACT_SEMANTIC_FIELD_TYPE_MISMATCH: status: many2one
```

The status semantic currently admits only `selection` and `char`. This is a
generic platform gap because Odoo uses the native statusbar widget for both
selection states and many2one stage relations.

## Implemented corrections

- `status` semantic now admits `many2one`; ordinary many2one fields still
  project to relation semantics.
- Odoo project widgets used by `project.task` now have explicit generic visual
  fallbacks instead of being treated as unknown:
  `statusbar_duration`, `priority_switch`,
  `project_task_state_selection`, `project`, `many2many_avatar_user`, and
  `subtasks_one2many`.
- Native `properties` fields project as technical, read-only readable values.
  Until a structured properties editor is declared, they cannot render as a
  char-like editable input.
- Contract V2 field descriptors admit `properties` as a value type, and status
  projection keeps properties read-only.
- When a form has multiple native statusbar occurrences, the workflow contract
  claims only the exact occurrence whose field matches `workflowContract.statusbar.field`.
  Other statusbars remain ordinary body occurrences.
- An unresolved raw native field context remains source evidence but no longer
  blocks an unrelated one2many modifier frame. A modifier that actually depends
  on `context_get` still fails at that dependency.
- The assembled contract cache is re-pinned to `v144`.

## Runtime acceptance

The current branch was built and deployed to the registered local.dev profile.

| Observation | Result |
| --- | --- |
| Project page `project.task` sub-contract | HTTP 200 |
| Direct `/f/project.task/1` contract | HTTP 200 |
| Workflow statusbar | visible, `状态：草稿` |
| Editable `task_properties` input | 0 |
| ContractGapError / page failure | none |
| Console/page errors | none |
| `make ci.local.iteration` | passed: 53 targets, 1481 tests, 12 static checks, 0 unmapped paths |
| `make ci.delivery.freeze.prepare` | passed; generated evidence current |

Evidence:

```text
.runtime/project-task-statusbar-m2o/direct-task-summary.json
.runtime/project-task-statusbar-m2o/direct-task-page.png
```

## Exclusions

- project-specific status field redesign
- permissions or stage mutation behavior
- database schema migration
- production deployment

## Current status

Implementation, local real-runtime acceptance, the local incremental gate and
freeze preparation passed. Exact-head PR integration remains pending.
