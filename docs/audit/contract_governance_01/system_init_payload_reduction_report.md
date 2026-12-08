# `system.init` payload reduction report

## Evidence status

The task-provided current `system.init` artifact is not accessible in the shared
filesystem. A search found no exact 771,263-byte artifact and no alternate
current `system.init` envelope under the workspace, `/tmp`, or `/mnt/data`.
Historical snapshots and `/tmp/practice-system-init.json` were not substituted.

The following numbers come from the owner's task description and are marked
`owner_reported`, not independently reverified in this batch:

| Observation | Value | Evidence status |
| --- | --- | --- |
| Compact current response | 771,263 bytes | owner_reported |
| Each release-gate object | 64,958 bytes | owner_reported |
| Capability rows | 57 | owner_reported |
| Capability groups | 8 | owner_reported |
| Top-level navigation tree | about 52.9 KiB | owner_reported |
| Scenario-surface navigation tree | about 54.1 KiB | owner_reported |
| Scene-subset candidate count | 56 | owner_reported |
| Product-scene catalogue count | 12 | owner_reported |
| Scene-ready contract count | 20 | owner_reported |
| Scene-shell count | 15 | owner_reported |
| Role configurations | 13 | owner_reported |

The structural findings below are independently confirmed from source and remain
valid without the missing artifact.

## Confirmed duplication and ownership findings

### 1. Capability entities are embedded in groups

`core/capability_provider.py::build_capability_groups` iterates the complete
capability list and runs:

```python
cap_copy = dict(cap)
cap_copy["group_key"] = group_key
cap_copy["group_label"] = bucket["label"]
cap_copy["group_sequence"] = idx + 1
bucket["capabilities"].append(cap_copy)
```

Therefore every grouped capability is a full duplicate except for group metadata
and the changed `group_sequence`. The field means:

- top-level capability: source grouping sequence;
- nested copy: sequence inside its group.

`session.ts` consumes only group metadata/counts and discards nested capability
objects. Recommendation: keep `capabilities` as the entity authority and make
groups reference capability keys plus a derived group-level sequence. Do not
delete nested objects until the Group type and guard expectations are migrated.

### 2. Scenario Surface duplicates the final navigation tree

`NavigationContractCompiler.compile` creates `scenario_surface` from authorized
nav/authority and later calls `_sync_scenario_surface_routes`, whose first action
is:

```python
surface["nav"] = deepcopy(nav)
```

The frontend consumer `parseScenarioSurface` requires
`scenario_surface.tree.centers`; it does not read `scenario_surface.nav` or
`scenario_surface.diagnostics`. Recommendation: treat `tree.centers` as the
Scenario presentation contract and remove the auxiliary nav/diagnostics copies
after checking backend release-operator and diagnostic consumers. Do not replace
Scenario centers with the main navigation tree; they are different projections.

### 3. Platform release gate is copied to multiple startup locations

`EffectiveDeliveryService.resolve` stores the gate object at:

```text
navigation.meta.platform_release_gate
```

`SystemInitHandler` then assigns the same dictionary projection to:

```text
nav_meta.platform_release_gate
edition_runtime.diagnostics.platform_release_gate
```

No direct frontend `system.init` consumer of the release-gate copies was found.
Backend runtime-preview services do consume `nav_meta.platform_release_gate`.
Recommendation: retain one canonical snapshot reference for runtime diagnostics
and expose a compact `snapshot_id/version/status` projection in user startup.

### 4. Top-level `nav` is a second navigation carrier

The final handler sets both:

```text
navigation.nav
data.nav
```

`session.loadAppInit` validates and uses `navigation.nav`; no direct read of the
top-level `result.nav` was found in the startup consumer. This is an additional
startup reduction candidate not present in the original nine-item summary.
Compatibility consumers outside the startup path still require a search before
removal.

### 5. `workspace_home` contains a second page orchestration surface

The builder returns `page_orchestration`, while the current Home consumer reads:

- title/subtitle from `page_contracts.home.page_orchestration.page`;
- risk/object data from `workspace_home`;
- selected display labels from `workspace_home.layout.texts`;
- work tasks from a separate `my.work.summary` request.

No direct read of `workspace_home.page_orchestration` was found in
`useWorkspaceHome.ts`. This must be audited with role-consistency and alternate
diagnostic consumers in CG-07 before any removal.

### 6. Several startup projections are stored but not semantically used

Candidates requiring targeted confirmation:

- `role_surface_map`
- `role_surface_provider_meta`
- `workspace_home_ref`
- `intent_catalog_ref`
- `scene_channel_selector`
- `scene_channel_source_ref`
- `edition_runtime` on the frontend path

These are not approved for deletion. Some may be management/diagnostic or server
readback data.

## Candidate reduction sequence

| Priority | Candidate | Precondition | Expected effect | Risk |
| --- | --- | --- | --- | --- |
| P1 | Capability groups reference capability keys | Update schema/type and every group consumer; preserve counts | Removes repeated full capability bodies | Medium |
| P1 | Remove Scenario Surface nav mirror | Prove no backend/release/diagnostic consumer | Removes near-duplicate nav tree | Medium |
| P1 | Single release-gate diagnostic snapshot | Preserve backend preview readback | Removes repeated large object | Medium-high |
| P1 | Remove top-level nav mirror | Prove no non-session compatibility path | Removes second nav tree | Medium |
| P1 | Trim unconsumed identity/role/diagnostic fields | Cover management and debug consumers | Reduces startup cognitive and byte load | Medium |
| P2 | Separate `workspace_home` data from page layout | CG-07 boundary proof | Clarifies page authority | Medium |
| P2 | Use referenced Scene-ready/detail contracts on demand | Preserve route-scoped hydration | Defers large page payloads | High |

## Schema implication

Reduction cannot be implemented safely while the startup contract is only four
top-level properties. The schema must first define the complete envelope, modes,
conditional fields and allowed diagnostic references. Removing fields before
that would make “declared but unconsumed” indistinguishable from accidental data
loss.
