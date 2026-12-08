# Navigation and Route Authority Audit

## Scope and sample

This audit is read-only and uses the same current-schema SystemInit sample as the
rest of this batch:

- consumer/source baseline: `e87c8ff6e4586da8fab25c1ace334753f83fe7a7`
- runtime sample source commit: `cea1d4297141b42ce7c3185780083e46fedb1874`
- database: disposable `sc-local-clean/sc_clean`
- login: `base.user_admin`
- response identity: `contract_mode=user`, boot with `workspace_home`
- route-authority principal: user `2`, company `1`, role `system_admin`
- compact response: 295,641 bytes, SHA-256 `64591df0804931926c6aa3f38185636f1bc06ae90d3d40973bfd2bbca1be5d8b`

The sample is a delivery observation, not a substitute for source tracing. Each
conclusion below is tied to the producer and consumer call chain.

## Actual production chain

1. `EffectiveDeliveryService.resolve()` obtains the published product policy and
   builds the effective delivery surface.
2. `MenuService.build_route_authority()` partitions visible, role-home,
   contextual, admin and denied entries into the route-authority buckets.
3. `NavigationContractCompiler.compile()` filters `navigation.nav` through that
   authority, projects canonical navigation carriers, invokes the Scenario
   Surface provider and copies its `nav` carrier into `scenario_surface`.
4. The same compiler projects final scene routes onto `tree.centers` and the
   navigation tree, then publishes `route_authority`, `integrity`, `meta`,
   `product_policy` and `scenario_surface`.
5. `SystemInitPayloadBuilder.project_user_response_surface()` removes
   `navigation.scenario_surface.nav` in `contract_mode=user`.
6. The web session consumes `navigation.nav` and
   `navigation.route_authority`; `parseScenarioSurface()` consumes only
   `scenario_surface.ok` and `scenario_surface.tree.centers`.

Relevant production locations:

- `addons/smart_core/delivery/effective_delivery_service.py`
- `addons/smart_core/delivery/menu_service.py`
- `addons/smart_core/delivery/navigation_contract_compiler.py`
- `addons/smart_core/core/system_init_payload_builder.py`

Relevant consumer locations:

- `frontend/apps/web/src/stores/session.ts`
- `frontend/apps/web/src/app/routeAuthority.ts`
- `frontend/apps/web/src/app/canonicalNavigation.ts`
- `frontend/apps/web/src/app/scenarioSurface.ts`
- `frontend/apps/web/src/router/index.ts`
- `frontend/apps/web/src/services/actionRoutePolicy.ts`

## User-response boundary

The current user sample contains:

| Carrier | Observation | Meaning |
| --- | --- | --- |
| `navigation.nav` | 1 root tree, 10 action-bearing objects in the source sample | rendered and admission-checked navigation tree |
| `navigation.route_authority` | 3 primary, 1 role-home, 0 contextual, 1 admin, 85 denied, 0 menu-container entries | authoritative admission partition |
| `navigation.integrity` | visible 2, authorized 5, missing authority 0 | final client-side closure assertion |
| `scenario_surface.tree.centers` | 1 center, 1 scenario, 0 direct center entries | presentation-only scenario-center projection |
| `scenario_surface.nav` | absent | removed by the user-response projection |
| `scenario_surface.diagnostics` | present | no current web startup consumer found |

`scenario_surface.nav` remains a backend composition input before user response
projection: the compiler uses provider `nav` for Scene shells and later route
projection. It must not be described as a client-facing mirror in user mode, and
it must not be deleted from the backend composition path without replacing or
proving its compile-time consumers.

## Route Authority partition

The six bucket names encode different authorization outcomes and must not be
collapsed:

| Bucket | Sample count | Consumer meaning |
| --- | ---: | --- |
| `primary_actions` | 3 | normal visible navigation/action admission |
| `role_home_actions` | 1 | role-home or declared target admission, including action-id-zero targets |
| `contextual_actions` | 0 | context-dependent route admission |
| `admin_actions` | 1 | administration route admission |
| `denied_actions` | 85 | explicit denial partition; absence would destroy the negative decision |
| `menu_containers` | 0 | action-less directory carriers authorized for navigation |

`normalizeRouteAuthorityContract()` validates the version, principal scope,
bucket shape and entry identity. `canonicalNavigation.ts` requires every
action-bearing navigation node to match an exact `(menu_id, action_id)` pair in
the non-denied authority, and the router reuses the same authority for direct
route admission. `denied_actions` is deliberately normalized but is not included
in `routeAuthorityEntries()`: denied rows remain an explicit negative partition
and must not be turned into positive routes.

The sample contains 84 denied rows with a positive action ID, 85 with a route,
and 0 with `entry_target`. These are explicit denial facts, not malformed
positive entries. The fields on denied rows must be evaluated with the denial
reason semantics rather than by the positive-navigation deletion rule.

## Field usage corrections

The earlier architecture document
`docs/architecture/route_entry_contract_field_layering_v1.md` remains the
migration design, but two of its statements are not current consumer facts:

1. `domain` and `context` are still projected for the page action path.
   `router/index.ts` copies both into `session.currentAction`;
   `ActionView.vue` consumes the context and passes action meta through
   `actionResolver.ts` and the request runtimes. Product collection/form pages
   now load Contract V2 through `/p/:sceneKey`, but the current action-meta path
   has not been fully removed. They remain page-level transitional fields until
   the entry-level request protocol replaces that path.
2. `source` is not only diagnostic. `canonicalNavigation.ts` copies
   `route_authority.<bucket>[].source` into the canonical navigation authority
   carrier and compares it with the server carrier. It must remain until that
   carrier is redesigned.

The field-level observations and consumer locations are recorded in
`route_authority_field_usage_matrix.csv`.

## Unique authority and duplication

| Fact | Current authority | Projection or duplicate | Conclusion |
| --- | --- | --- | --- |
| Entry admission | `navigation.route_authority` | filtered `navigation.nav`; canonical navigation carrier | route authority is authoritative; nav is its filtered projection |
| Principal scope | `route_authority.principal_scope` | session expected principal | keep explicit scope; mismatch fails closed |
| Product policy | `navigation.product_policy` | backend release and diagnostic surfaces | no direct Web startup consumer found; retain for backend/release consumers |
| Scenario center presentation | Scenario Surface provider | `scenario_surface.tree.centers` | presentation-only; must preserve authoritative empty centers |
| Scenario navigation mirror | compiler-owned `scenario_surface.nav` | no user-mode client carrier after projection | backend compile input; not a client authority |
| Release gate | nav_meta first, then Edition diagnostics fallback | compact reference | one fact, one selected summary; retain reference identity |

## Guard coverage

| Guard | What is proven | Remaining gap |
| --- | --- | --- |
| `verify.backend.navigation_delivery.unit` | navigation delivery, authority counts, scene shell and selected payload semantics | no complete Schema execution |
| `verify.frontend.navigation_shell.unit` | canonical nav and scenario-center parsing | no every-field producer/consumer closure |
| `verify.p0.user_navigation_preview.unit` / `.orm` / `.runtime` | user release preview versus startup navigation, when the required identity is available | runtime identity remains environment-bound |
| `verify.frontend_page_contract_orchestration_consumption.guard` | page orchestration consumption | no direct Route Authority field registry |
| `verify.scenario_surface_projection_guard` | Scenario Surface projection and authorized route propagation | no user-response mirror deletion assertion by itself |

There is no single guard that performs the complete
`route_authority → nav → canonical carrier → router` closure for every field.
The missing check belongs in P4 validation, but its expected declarations must
come from P0 `smart_core`, not from the frontend.

## Review decisions deferred

- Do not collapse the six Route Authority buckets.
- Do not remove `denied_actions` or reinterpret denied rows as executable routes.
- Do not remove `model`, `view_modes`, `view_id`, `domain` or `context` before
  the entry-level request protocol replaces their current page consumers.
- Do not delete the backend `scenario_surface.nav` composition input without
  validating Scene-shell and release-freeze consumers.
- Do not treat `scenario_surface.diagnostics` as a Web startup requirement until
  a consumer is found or the diagnostic boundary is explicitly declared.
