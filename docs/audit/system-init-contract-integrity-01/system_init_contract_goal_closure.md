# SystemInit Contract Goal Closure

## Outcome

The SystemInit contract-integrity backlog SI-01 through SI-12 is closed at
source and guard level. This closes the startup contract plan; it does not
authorize field deletion, deployment or product acceptance.

## Final boundaries

### SI-10 cache identity

`sc.product.policy.published_route_authority` is process-cached only with:

- database name;
- principal user;
- selected company;
- allowed company context;
- superuser mode;
- delivery product context;
- native principal group signature.

The group signature includes native group IDs and XMLID projection, so a group
membership or implied-group change cannot reuse another principal's authority.
The startup response itself has no cross-request assembled payload cache and no
incremental patch protocol. Adding one remains a separate performance change
that requires a new identity, invalidation and rollback contract.

### SI-11 Route Authority consumers

The machine-readable field matrix is
`docs/architecture/route_authority_field_layering_v1.json`. It records the six
authority buckets and the current consumer or retention decision for every
contested field.

The guard proves:

- all six buckets remain normalized;
- `denied_actions` stays an explicit negative partition and is not promoted by
  `routeAuthorityEntries`;
- `model`, `view_modes`, `view_id`, `domain` and `context` still have page
  consumers and therefore have an entry-protocol removal gate;
- `source` remains represented in canonical navigation provenance;
- backend/diagnostic fields have an explicit reason for remaining client-visible.

This replaces the stale "no consumer" claims in the older field-layering design.
It does not implement `entry_key` or remove transitional fields.

### SI-12 Scenario Surface boundary

The compiler retains the Scenario Surface provider `nav` as a backend compile
input for scene shells and final route projection. The SystemInit user-response
projection removes only that mirror while preserving authoritative
`tree.centers`, including an empty-center result. Non-user contract modes retain
the compile mirror for backend/diagnostic use.

The frontend Scenario Surface parser consumes `tree.centers` and has no fallback
to the compile-time mirror.

### Review remediation

The closure was revalidated with negative cases at both ends of each boundary:

- every Route Authority bucket must be explicitly delivered as an array;
- `route_authority.source` and `entry.source` are separate facts with separate
  consumers;
- a delivered Scenario Surface requires `ok=true` and array `tree.centers`;
- the cache guard parses the actual `published_route_authority` decorator and
  rejects omission of any one of the six product-context keys;
- an unavailable principal group signature raises and bypasses the process
  cache instead of reusing an empty-key authority;
- replay extraction binds the expected HEAD and deterministic attempt identity.

## Validation

- `make verify.system_init.contract.closure.guard`
- `python3 addons/smart_core/tests/test_navigation_contract_compiler.py`
- `python3 addons/smart_core/tests/test_system_init_payload_builder_semantics.py`
- principal group signature request-scope unit and ORM tests
- `verify.backend.navigation_delivery.unit`
- `make ci.local.iteration`
- exact-head required PR CI

## Remaining decision

Independent owner review decides whether to merge the contract-governance PR.
No navigation, permission or business execution behavior is changed by this
closure boundary.
