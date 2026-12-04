# Retire Business Category 01 - 2026-12-04

## Product Result

Retire the development-phase `sc.business.category` artifact after product
scenarioization. Product scenario definitions and their native menu/action entries
become the only user-facing handling directory. Contract V2 becomes the only
maintained form-structure source.

## Layer Boundary

| Item | Declaration |
| --- | --- |
| Formal Product Layer | P1 construction product definition with P0 contract consumption |
| Layer Target | Product scenario directory, native business fields, Contract V2 assembly |
| Module | `smart_core`, `smart_construction_core` |
| Standard vs User-Specific | Construction industry standard |
| Why Here | P1 owns construction menus, actions, scenarios and business models; P0 owns generic page contracts |
| Why Not Elsewhere | The frontend, a compatibility model or a generated database must not preserve the duplicate fact source |
| Blast Radius | Category model/seed/menu/action/view/ACL, category fields and domains on business models, Contract V2 form/default/relation projection |

## Runtime Facts Before Retirement

- `sc.business.category`: 62 active definitions.
- Domain split: finance 32, material 11, site 7, contract 6, invoice_tax 6.
- 54 category definitions referenced an Action; 8 did not.
- 61 definitions carried a separate form policy.
- `sc.product.scenario`: 49 definitions.
- `sc.product.scenario.entry`: 143 native navigation bindings.
- 27 Actions were independently declared by both category and scenario facts.
- `ui.business.config.contract`: 142 maintained form contracts.

## Decision

Development has no generated database that must be preserved. Do not introduce a
migration model, compatibility field or dual-write period.

- Remove `sc.business.category` and its product surface.
- Remove category fields from business models and their domains, contexts and tests.
- Remove category form/default/relation projection from Contract V2.
- Keep `sc.product.scenario` and `sc.product.scenario.entry` as the scenario directory.
- Keep `ui.business.config.contract` as the form structure authority.

## Fact Authority

| Product fact | Sole authority |
| --- | --- |
| Scenario and center organization | `sc.product.scenario` plus the maintained center definitions |
| Navigation projection | `sc.product.scenario.entry`, limited to native menu/action, intent and sequence |
| Execution capability | Native menu, Action, ACL and record rules |
| Form structure | `ui.business.config.contract` |
| Business handling distinction | Native business-model fields |
| `sc.business.category` | Retired; no compatibility model or second directory |

Configuration records are product facts. Contract V2 is the platform-generated
projection of those facts after Odoo-native resolution, authorization and
assembly. It is not configuration data and must not become a second fact source.

The regenerated product organization contains 49 scenarios, 142 organized pages,
142 unique scenario-entry bindings and 24 direct platform pages. The only
actionless scenario entry is `smart_construction_core.menu_sc_workspace_home`: it
is the declared scene homepage with `entry_target_policy=scene_entry` and a
maintained `target_scene_key`, not a missing native window action.

## Verification

The configuration facts were verified directly, without testing Odoo's generic ORM,
ACL or view parser behavior.

| Check | Result |
| --- | --- |
| `verify.business_config.unit` | PASS; retirement guard reports the exact eight-field scenario-entry projection and no retired category tokens |
| `verify.product.scenario.organization.unit` | PASS; 16 tests; 49 scenarios, 142/142 organized pages, 24 direct pages and regenerated artifacts agree |
| `verify.industry_product_configuration.capability` | PASS; 2 audiences, 8 cards, 6 categories and 19 capabilities |
| `verify.native_business.declarations.guard` | PASS with no missing declarations |
| `verify.contract.entry_equivalence.guard` | PASS; 10 tests |
| `verify.product.menu.contract_v1.guard` | PASS; locked product menu is internally consistent and runtime-aligned |
| `verify.test.coverage.registry` | PASS; every declared test group is gated or dispositioned |
| `verify.guard.registry` | PASS; 1,661 scripts audited |
| `TestBusinessCategoryRetirementFacts` on a fresh disposable database | PASS; 5/5 tests, receipt `.runtime/test-baseline/1796364747661813979/receipt.json` |

The remote verification surface is synchronized with the same fact boundary:
`scripts/verify/business_category_retirement_guard.py` is consumed by
`verify.business_config.unit`, which is part of the frontend PR/release unit
lanes. Stale dispositions for the deleted category audits were retired and the
lane-coverage baseline was deliberately re-frozen.

Regeneration left the semantic registry and both frontend semantic carriers
byte-identical. Only the generated domain-field semantics changed by removing
`sc.expense.claim.business_category_id -> relation`; this is retired
configuration-fact projection, not a semantic or rendering mechanism change.

The fresh database facts prove:

- `sc.business.category`, its model data, menu, Action and business fields are absent.
- Handling Actions distinguish work through native business fields such as
  `handling_kind`, `funding_type`, `income_category`, `payment_family`,
  `operation_type` and `settlement_type`.
- Persisted scenario entries match the maintained scenario surface and contain no
  policy, default-value, approval or attachment fields.
- `menu_sc_workspace_home` is the sole actionless entry and resolves through the
  declared scene-entry target.
- Maintained form contracts contain no retired category authority.

`make ci.local.iteration` was not used as the delivery decision for this
configuration-fact iteration. It correctly fail-closed on the large set of removed
historical audit/tool paths; the owner scoped this result to direct configuration
targets and database fact readback. Exact-head remote PR CI remains required.

## Rollback

Revert the retirement commits and rebuild the development database from the
previous source. No generated database migration is involved.
