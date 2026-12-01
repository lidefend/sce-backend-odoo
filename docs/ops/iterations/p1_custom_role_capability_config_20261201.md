# P1 Custom Role Capability Configuration 2026-12-01

## Ownership

- Formal Product Layer: P1 construction industry standard product
- Layer Target: enterprise role composition, capability bundles and personnel assignment
- Module: `smart_construction_core`
- Standard vs User-Specific: construction industry standard
- Why Here: the product owns capability contracts, role composition and native group projection.
- Why Not Elsewhere: `smart_core` owns native execution, P2 owns customer differences, P3 stores configured choices, and P4 verifies delivery.
- Blast Radius: role/version forms, capability registry and contracts, personnel permission form and related ORM tests.
- Exclusions: no frontend source change, customer-specific role, automatic migration, deployment or persistent database write.

## Implementation

The enterprise role editor uses product-owned capability packages and concrete
capabilities. Packages are expanded into individual capability rows before
publication; the immutable backend authority snapshot remains keyed by concrete
capability and native group closure.

`required_roles` is now only a product-default recommendation. It no longer
prevents an enterprise custom role from selecting an otherwise verified
capability. Sensitive capabilities remain composable as a separate risk class
and expose `requires_separate_authorization`; ordinary write operations do not
implicitly carry approval authority.

The personnel data-permission page now shows active enterprise business roles
and opens the existing role-assignment workflow. It no longer presents native
`res.groups` as a business role selector.

Role publication rejects capability closures containing platform, system or
system-configuration privilege groups. Native ACL, record rules and company or
project scope remain the execution authority.

## Validation Responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | repository preflight | always |
| owning module baseline coverage | deferred_remote | exact-head PR CI | P1 permission behavior |
| focused changed tests | required | capability, role and data-permission tests | new behavior |
| contract/schema/consumer | required | user-permission contract boundary unit | role authority changes |
| frontend lint/type/build | excluded | n/a | no frontend source changed |
| runtime/browser journey | required | governed isolated ORM first | user-visible role assignment surface |
| remote required gates | required | exact-head PR CI | integration and merge |

## Result

Local implementation and affected validation passed:

- `verify.business_capability.authorization.unit`: 13 tests passed.
- `verify.user_permission_view_contract_boundary.unit`: 10 tests passed.
- `verify.frontend.dev.incremental.unit`: 314 tests passed.
- `verify.business_capability.authorization.orm`: 21 tests passed.
- `verify.business_role.orm`: 57 tests passed.
- `verify.changed_tests.orm`: 114 tests passed.
- `make ci.local.iteration`: PASS, 14 required targets and 815 observed tests
  across frontend, backend and governance layers; the owning-module baseline
  remains deferred to exact-head remote CI.
- `make ci.delivery.freeze.prepare`: PASS; generated evidence is current.

Three source-adjacent test rounds failed before convergence:

1. The capability package lint used the three-segment capability-key regex for a
   two-segment package identity. A dedicated package-key schema fixed the
   validation tool. The failure is retained in
   `capability-authorization-orm.log`.
2. The affected ORM expectations had not yet included the native task entry
   scope and the new role-assignment button identity. After those explicit
   contract facts were pinned, the 114-test execution passed. Both failed logs
   are retained.
3. The final role model added a visible configuration state for unpublished
   roles. Its new test helper passed `code` twice, producing a test-code error
   before exercising product behavior. The helper was corrected and the exact
   role target passed 57 tests; the original failed iteration log is retained.

No persistent database or deployment mutation has been performed. The local
candidate is committed. Exact-head PR CI, independent review, merge, deployment
and user acceptance remain pending.

## PR #1091 remote integration

The first exact-head remote run found one product binding defect:
`capability_registry.py` caught `CapabilityCompositionError` without importing
it. The local source fix now imports the exception explicitly.
`verify.python_name_binding`, the 13 authorization unit tests and the 21
capability ORM tests passed on the fix candidate. The first remote failure is
retained as evidence; all required checks must rerun on the new exact head.
