# SystemInit Contract Integrity Backlog

These items are ordered by dependency. No item authorizes field removal by itself.

| ID | Priority | Work | Required before implementation |
| --- | --- | --- | --- |
| SI-01 | P0 | Choose one formal SystemInit envelope schema source and define unknown-field policy | Owner confirms extension and diagnostic namespaces |
| SI-02 | P0 | Align/generate `AppInitResponse` from the selected schema | SI-01 |
| SI-03 | P0 | Add one runtime response decoder that composes existing local decoders | SI-01, SI-02 |
| SI-04 | P0 | Encode boot/preload/debug and user/HUD conditional requirements | Conditional matrix reviewed |
| SI-05 | P1 | Resolve `preload` delivery and the disconnected `scene_governance` producer → `startup_inspect` → store → UI chain | Owner decides reconnect or retire the old diagnostic chain |
| SI-06 | P1 | Resolve `version.scene_version` versus frontend top-level `scene_version` | Confirm no compatibility consumer needs the wrong alias |
| SI-07 | P1 | Classify fields with no current web consumer by actual owning client | Confirm other clients and diagnostics |
| SI-08 | P1 | Add producer-consumer field registry and automatic consistency guard | SI-01 through SI-04 |
| SI-09 | P1 | Add final response validation on the backend and decode failure tests on the frontend | SI-03 |
| SI-10 | P2 | Assess cache identity and incremental update only after envelope closure | SI-01 through SI-09 |
| SI-11 | P1 | Define the Route Authority migration by actual field consumers, not the older no-consumer labels | `route_authority_field_usage_matrix.csv` review |
| SI-12 | P1 | Separate backend Scenario Surface compile inputs from user-response presentation carriers | `navigation_authority_audit.md` review |

## SI-01 acceptance

- Every observed and conditional field is declared or explicitly excluded.
- Requiredness, nullability, defaults and unknown-field behavior are explicit.
- The schema has a live validation entrypoint.

## SI-03 acceptance

- Unknown top-level fields fail closed according to the declared policy.
- Missing required fields fail before the session store mutates state.
- Existing `normalizeRecordContext`, Scenario Surface and partial capability
  handling become sub-decoders rather than competing contract authorities.

## SI-05 acceptance

- Choose one canonical delivery path for debug `scene_governance`.
- If retained, the backend carries it at the declared path, the store assigns
  from that exact path and an end-to-end Guard proves producer → transport →
  store → UI.
- If retired, remove or explicitly retire the producer, store state and UI read
  sites without leaving a false consumer claim.
- Resolve whether `preload` should be a declared field, a debug-only carrier or
  a removed producer branch.

## SI-08 acceptance

- Every formal field maps to a producer, authority, consumer and lifecycle.
- A declared field without a consumer is either documented as externally consumed
  or reported.
- A consumed field without a declaration fails the guard.
