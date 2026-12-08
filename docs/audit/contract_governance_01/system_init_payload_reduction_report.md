# `system.init` payload reduction report

## Evidence status

A current full payload was obtained from the isolated clean validation profile
after this audit was resumed:

- Candidate: `787f966906c1e8657516ad90d4deefa1d400442e`
- Environment: `sc-contract-governance-clean/sc_contract_governance_clean`
- Identity: `base.user_admin`
- Request: Web startup with `scene_ready_mode=registry` and
  `with=["workspace_home"]`
- Compact bytes: `468168`
- Top-level data fields: `28`
- Full payload: `.runtime/contract-governance-01/system-init-current.json`
- Structured metrics:
  `docs/audit/contract_governance_01/system_init_sample_metrics.json`

The sample was executed through the governed Odoo container shell because the
local nginx entry lacked its route-map mount. It proves the handler output and
consumer shape, but is not claimed as nginx-entry acceptance.

The owner's earlier artifact remains unavailable and its role/runtime was
different. Those observations are retained only as `owner_reported` comparison
data:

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

The structural findings below are confirmed both from source and from the current
full sample.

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

- top-level capability: the capability source's group-sort sequence;
- nested copy: `idx + 1`, where `idx` is the position in the complete capability
  list passed to this invocation;
- group object: a contiguous `1..N` sequence assigned after group sorting.

The nested value is **not** a group-local rank. For an input order `A, B, A`,
the two members of group A have `group_sequence` values `1` and `3`.

Current sample: 46 top-level capabilities and 46 nested copies across 5 groups.
Forty-four copies differ only in `group_sequence`; two are byte-identical. The
top-level array is 32,944 compact bytes; the nested copies are 32,935 bytes.

`session.ts` consumes only group metadata/counts and discards nested capability
objects. Recommendation: keep `capabilities` as the entity authority and make
groups reference capability keys plus the preserved original input index needed
to reproduce member order. Do not delete nested objects until the Group type,
ordering behavior and guard expectations are migrated.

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

Current sample: `navigation.nav` and `scenario_surface.nav` are byte-identical
7,004-byte arrays with SHA-256
`5e4ebd5ddfe69fc8b695132560be99f0b6c94be8be5555c1dd26f17f899bbbe9`.
`scenario_surface.tree.centers` is 2,161 bytes and diagnostics is 215 bytes.

### 3. Platform release gate is copied to multiple startup locations

`EffectiveDeliveryService.resolve` creates one release-gate result.
`SystemInitHandler` assigns the same dictionary projection to:

```text
nav_meta.platform_release_gate
edition_runtime.diagnostics.platform_release_gate
```

The current sample contains these two byte-identical 65,989-byte objects. A
third `navigation.meta.platform_release_gate` carrier exists only when delivery
meta supplies it and is absent from this sample. No direct frontend
`system.init` consumer of the release-gate copies was found.
Backend runtime-preview services do consume `nav_meta.platform_release_gate`.
Recommendation: retain one canonical snapshot reference for runtime diagnostics
and expose a compact `snapshot_id/version/status` projection in user startup.

### 4. Top-level `nav` candidate is closed as absent

Source contains a transient `data["nav"]` assignment, but the final carrier
cleanup removes it in user mode. The current full sample confirms that
top-level `data.nav` is absent. This is not a live reduction item.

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
| P1 | Trim unconsumed identity/role/diagnostic fields | Cover management and debug consumers | Reduces startup cognitive and byte load | Medium |
| P2 | Separate `workspace_home` data from page layout | CG-07 boundary proof | Clarifies page authority | Medium |
| P2 | Use referenced Scene-ready/detail contracts on demand | Preserve route-scoped hydration | Defers large page payloads | High |

## Schema implication

Reduction cannot be implemented safely while the startup contract is only four
top-level properties. The schema must first define the complete envelope, modes,
conditional fields and allowed diagnostic references. Removing fields before
that would make “declared but unconsumed” indistinguishable from accidental data
loss.
