# Daily Runtime Entry Group Cleanup 01

## Identity

- Branch: `fix/daily-runtime-entry-group-cleanup-20261207`
- Base: `187a2340bd7356697664134aa27a17a995f0250a`
- Layer: P1 construction-product upgrade compatibility

## Failure

The exact-main daily release synced revision
`187a2340bd7356697664134aa27a17a995f0250a`, allocated product version
`1.0.0-rc.52`, built the frontend and refreshed all three duties.

Platform control upgraded, but demo and practice failed during
`cleanup_entry_visibility_groups` while loading
`smart_construction_core/data/menu_action_group_parity.xml`.

The first effective exception was:

```text
ValueError: Invalid field ir.actions.actions.groups_id
```

The historical cleanup searched the abstract action model instead of the
concrete action models that declare `groups_id`. Fresh test databases had no
retired entry groups, so the faulty branch was not reached there.

## Repair

- Enumerate concrete action models and query only models whose field set
  contains `groups_id`.
- Detach each retired group from every matching concrete action before deleting
  the group.
- Add a historical-upgrade regression that creates a retired group and attaches
  it to a menu, concrete act-window action, parent group and record rule.

## Verification Responsibility

| Gate | State | Entry |
| --- | --- | --- |
| Historical cleanup ORM | required | `verify.business_role.menu_scene_authority.orm` |
| Exact-head PR CI | required | protected PR required checks |
| Daily release resume | required | `daily.runtime.main.release` from `duty-upgrade` |
| Served identity readback | required | `/t/demo/api/runtime-version` and build identity |

## Evidence

| Check | Result | Count | Evidence |
| --- | --- | --- | --- |
| Historical cleanup regression | PASS | 1 | `.runtime/daily-runtime-entry-group-cleanup/targeted-r1.log` |
| Menu/scene authority owning class | PASS | 15 | `.runtime/daily-runtime-entry-group-cleanup/menu-scene-authority.log` |
| Workflow and backend selection contracts | PASS | 93 + 42 + 32 + 21 | workflow, impact, ownership and coverage guards |

## Boundaries

- No scene or Contract V2 product semantic change.
- No ACL redesign.
- No persistent customer data write outside the governed daily deployment.
- No merge or deployment claim before exact-head checks and runtime readback.
