# SYSTEM-INIT-CONSUMER-CLOSURE-01

## Scope

Current main: `2fcb8767f8edeedfbc17f1c4bf6165c462420a54`.

This P0 governance batch classifies every SystemInit top-level field by client
lifecycle and binds declared Web consumers to actual source reads.

## Layer and boundaries

- Formal Product Layer: P0 platform kernel.
- Layer Target: SystemInit V2 client lifecycle and producer-consumer metadata.
- Standard vs User-Specific: platform-generic contract governance.
- Why Here: P0 owns the SystemInit envelope; P4 verifies declaration and usage.
- Why Not Elsewhere: P1/P2 supply product facts and do not define startup transport.
- Blast Radius: Schema metadata, generated contract artifacts, existing guard and CI routing.

## Exclusions

- No top-level field deletion or payload-size reduction.
- No cache or incremental delivery implementation.
- No navigation, Scene or business authorization redesign.
- No database migration, deployment or release snapshot refresh.

## Result

The SystemInit YAML now declares four exclusive client lifecycles:

- `startup`: read by the baseline startup contract or session state;
- `on_demand`: delivered only through an explicit later demand;
- `diagnostic`: server or HUD/debug evidence;
- `extension`: optional product-extension carriers.

Every startup and on-demand field declares a concrete Web source file and token.
Fields without a baseline Web consumer declare an explicit backend-only reason.

The Schema also declares the exact local-decoder bindings used inside the
startup boundary. The existing startup decoder now rejects malformed
Scene-ready collections before Scene registry publication, including rows
without a Scene identity, duplicate identities, inconsistent
`meta.scene_count`, and an `active_scene_key` outside the delivered collection.
The same boundary continues to run the capability, record-context, Page
Orchestration, error-state, Route Authority and Scenario Surface decoders.

## Validation

The existing `verify.system_init.contract.schema.guard` checks:

- exact lifecycle partition of every Schema property;
- no duplicate or unknown lifecycle entries;
- on-demand fields are not boot-required;
- `workspace_home` remains the preload on-demand carrier;
- every startup/on-demand field has live consumer evidence;
- every consumer path exists and contains its declared read token;
- every non-consumed field has a backend/diagnostic/extension disposition;
- generated Python and TypeScript artifacts remain current without injecting
  governance-only consumer metadata into the browser runtime constant.
- the declared local-decoder binding set is exact, every decoder path and token
  remains live, and Session commits startup state only after
  `decodeSystemInitResponse` returns.
- The backend planner accepts a generation-only diff only when one included
  audit explicitly covers every changed contract-generation input; otherwise it
  remains fail-closed.

Focused validation:

- `verify.system_init.contract.schema.guard`: 31 tests passed.
- `verify.frontend.system_init.contract.unit`: 24 tests passed.
- `verify.frontend.typecheck.strict`: passed.
- `scripts/ci/test_backend_suite_plan.py`: 95 tests passed.

The follow-up mode-condition hardening raises the SystemInit guard to 26 tests
and verifies:

- JSON Schema `allOf` contract-mode rules exactly match
  `x-sce-contract-modes`;
- backend-only fields do not gain an undeclared Session read or cast;
- Debug and HUD mode carriers can coexist;
- Debug+HUD still fails when required HUD carriers are absent;
- governance-only consumer metadata is absent from the browser runtime constant.

The object-policy hardening raises the SystemInit guard to 27 tests and makes
every top-level object carrier and object-array item declare its
`additionalProperties` policy explicitly. It also checks referenced object
definitions and Debug inspection carriers, rejecting implicit openness.

The local-decoder hardening raises the guard to 28 tests and binds the existing
startup decoders to the Schema. The frontend decoder suite rises to 21 tests by
making Scene identity, duplicate identity, count metadata and active-Scene
consistency fail before registry publication instead of silently dropping rows,
including when the Scene collection itself is absent.

## Second review remediation

The object-policy guard now recursively traverses `$defs`, properties, array
items, `$ref`, `allOf`, `anyOf`, `oneOf`, `not` and object-valued
`additionalProperties`. Deep object carriers found by the new traversal declare
their extension policy explicitly; a missing nested policy now fails the guard.

Client-consumer evidence is evaluated against executable TypeScript after
comments, interfaces and type aliases are blanked. Consumer entries declare
`read` or `stored_only`. `role_surface_map` and `workspace_home_ref` are
explicitly `stored_only`; they are not described as complete business
consumers. Backend-only field detection now covers direct member access,
optional chaining, string bracket access, destructuring and local aliases.

The frontend suite adds a Session-store behavior test proving decoded startup
fields reach their concrete state, including user, capabilities, capability
groups, role surface map, record context, page contracts, Scene-ready contract,
workspace home, product facts, route authority and Scenario Surface.

The final Scene identity boundary requires `scene.key` and `page.scene_key` to
match when both are present, while retaining the single-carrier forms and
normalized duplicate detection. Backend-only alias analysis now follows the
transitive closure of local aliases rather than one hop only.

The read-only runtime replay runs on the disposable `local.test` template and
covers administrator, project manager and restricted project user principals.
Each principal's real `system.init` response is compressed into the test log,
extracted on the host and passed through the production frontend decoder. The
successful replay observed 7 Scenes for the administrator, 80 for the project
manager and 13 for the restricted project user, with unique Scene identities,
matching `scene_count` metadata and valid principal scope. The attempt database
is a fresh disposable clone; no persistent development data, migration,
deployment or product business data was modified.

The published topic was synchronized with exact main while preserving reviewed
history. The only conflict was a generated inventory; the governed merge used
the mainline version and the combined tree is regenerated before publication.

## UI Contract V2 consumer evidence

The same governance batch now hardens the existing Unified Page Contract V2
consumer checks. Required TypeScript and Vue evidence is evaluated after
line, block and HTML comments are blanked. Existing executable-token checks and
the complete frontend cache-boundary contract use the shared evidence helper,
so an old call or cache policy retained only in a comment no longer proves
consumption.

This is verification-tooling governance only. No UI Contract V2 Schema,
renderer, action, permission or business execution behavior changes.

Focused validation:

- `verify.unified_page_contract.v2.web_consumer`: 17 tests and guard passed.
- `verify.unified_page_contract.v2.assembler`: 63 tests and guard passed.
- `verify.unified_page_contract.v2.guard_inventory`: passed.
- The guard-inventory source is explicitly selected by both the local planner and
  path-ownership registry instead of falling through to an unmapped path.

## Final contract-integrity backlog closure

The SystemInit contract-integrity backlog SI-01 through SI-12 is now closed.
The final batch adds one executable closure guard for the remaining boundaries:

- SI-10 cache identity: the published route-authority ORM cache binds database,
  principal, selected company, allowed companies, superuser mode, delivery
  product context, and native group signature. The startup response has no
  cross-request assembled cache or incremental patch protocol.
- SI-11 Route Authority consumers: the actual `model`, `view_modes`, `view_id`,
  `domain`, `context`, `source`, `allowed_operation` and target consumers are
  declared in `route_authority_field_layering_v1.json`; transitional fields
  require an entry-protocol removal gate, and denied actions remain a negative
  partition.
- SI-12 Scenario Surface: the compiler retains provider `nav` for backend scene
  shells and final route projection; only the user-response mirror is removed,
  while `tree.centers` and non-user carriers remain authoritative.

No field deletion, permission change, navigation redesign or business execution
change is introduced.

Additional validation:

- `verify.system_init.contract.closure.guard`: 5 tests and guard passed.
- `verify.unified_page_contract.v2.guard_inventory`: 2 tests and guard passed.
- `test_navigation_contract_compiler.py`: 8 tests passed.
- `test_system_init_payload_builder_semantics.py`: 34 tests passed.
- Principal group request-scope unit: 5 tests passed.
- `verify.smart_core.principal_group_request_scope.orm`: 5 ORM tests passed.
- `ci.local.iteration`: passed 28 affected targets.

## Review remediation

Independent review reproduced three contract-boundary gaps:

1. Route Authority bucket absence and `null` were treated as an empty array by
   the frontend decoder.
2. The SystemInit Schema accepted malformed Scenario Surface deliveries that the
   Web parser rejected.
3. The cache guard searched the whole product-policy source instead of the
   actual `published_route_authority` decorator, and signature failure returned
   an empty cache key.

The remediation now:

- requires all six Route Authority buckets to be arrays at the SystemInit decode
  boundary while preserving `[]` as an authoritative empty partition;
- splits `route_authority.source` from `entry.source` in the field matrix;
- requires delivered Scenario Surface values to have `ok=true` and array
  `tree.centers` in both backend Schema and Web decoder;
- uses a real HUD payload to prove the compile mirror remains available;
- validates the actual `published_route_authority` decorator argument by
  argument, including all six product-context keys;
- raises when principal group identity cannot be signed so authorization is
  rebuilt without the process cache;
- selects replay receipts by exact HEAD and deterministic attempt identity.

Review remediation validation:

- `verify.system_init.contract.closure.guard`: 7 tests and guard passed.
- `verify.system_init.contract.schema.guard`: 13 Schema tests plus guards passed.
- `verify.frontend.system_init.contract.unit`: 25 decoder tests passed.
- `verify.smart_core.principal_group_request_scope.orm`: 6 ORM tests passed.
- Scene-ready replay extractor: deterministic HEAD/attempt selection tests passed.

The clean candidate `56026a76c0cf1b83a098b4f09142fa49cf40267b`
re-ran the affected local surface after adding the focused backend planner
mapping for the request-scope ORM test:

- `ci.local.iteration`: passed with 35 affected targets reused from unchanged
  inputs and no blocked or not-run target.
- `verify.system_init.contract.schema.guard`: 39 tests passed across the Schema,
  closure and dictionary-scope guards.
- `verify.frontend.system_init.contract.unit`: 26 tests passed, including all six
  Route Authority buckets and malformed Scenario Surface negatives.
- `verify.ci.backend_plan.exact`: selected only
  `TestPrincipalGroupSignatureRequestScopeORM` and
  `TestSystemInitContractSchema` for `smart_core`.
- `verify.smart_core.principal_group_request_scope.orm`: 6 real ORM tests passed.
- Scene-ready replay extractor: 2 deterministic selection tests passed.

The three-role runtime replay used the exact receipt
`.runtime/test-baseline/1796793675472438707/receipt.json`, whose `head` is
`56026a76c0cf1b83a098b4f09142fa49cf40267b`. The production frontend decoder
accepted the administrator, project manager and restricted project user
responses with Scene counts 7, 80 and 13.

The published topic was then synchronized again with exact current main
`2fcb8767f8edeedfbc17f1c4bf6165c462420a54` through the governed
`workspace.branch.merge-main` start/finish path. The only conflict was the
generated complexity report, which was rebuilt from the merged source tree.

Remote integration remains a separate status: PR #1180 stays open until the
four required checks pass on the published exact HEAD and the owner completes
review. This record does not claim deployment or browser user acceptance.
