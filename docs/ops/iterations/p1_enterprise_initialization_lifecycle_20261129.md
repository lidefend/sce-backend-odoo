# P1 product configuration lifecycle

## Scope

| Field | Value |
| --- | --- |
| Formal Product Layer | P1 construction industry standard |
| Layer Target | scenario product declaration, business catalog and activation scope |
| Module | `smart_construction_core`, `smart_construction_scene` |
| Standard vs User-Specific | Construction standard |
| Why Here | Core declares the scenario surface; Scene owns tenant business activation. |
| Why Not Elsewhere | The frontend must not special-case a lifecycle scene, and P0 must not acquire construction semantics. |
| Blast Radius | Every scenario owned by `construction.center.product_configuration`; existing business-center activation remains unchanged. |

## Observed contradiction

Runtime `business_catalog()` returned:

```json
{
  "scene_key": "config.enterprise_initialization",
  "enablement_scope": "business.v1",
  "tenant_enabled": false,
  "status_label": "未启用",
  "actions": [{"key": "enable", "label": "启用", "enabled": true}]
}
```

At the same time, the native initialization menu was published, authorized and
reachable through direct configuration delivery.

## Expected invariant

All product-configuration scenarios are configuration delivery/lifecycle
surfaces. Their availability is derived from published native pages and current
role authority. They are not tenant business scenarios, have no user-controlled
enable action, and cannot be stored as `business.v1` selections. Enterprise
initialization additionally retains the distinct `enterprise_initialization`
scope.

## Status

- Baseline: `8bde848de983b66e814735c7d8e905dac1c0e578`
- Branch: `fix/p1-product-configuration-lifecycle-20261129`
- Unified scope declaration:
  - `config.enterprise_initialization` -> `enterprise_initialization`
  - other five product-configuration scenarios -> `configuration`
  - business catalog accepts only `business.v1`
- Local targeted iteration: PASS, 13 affected targets
  - publication consumers: 294 tests
  - smart construction core navigation ORM: 43 tests
  - smart construction scene ORM: 86 tests
  - changed acceptance fixture classes: 22 tests
- A fixture regression was found and fixed: the acceptance fixture no longer
  attempts to enable product-configuration scenarios as business scenarios.
- Generated evidence change is limited to deterministic source-line counts in
  `complexity_budget_report.md` and `split_plan_queue.md`.
- Exact-head PR integration and deployed browser verification remain pending.
