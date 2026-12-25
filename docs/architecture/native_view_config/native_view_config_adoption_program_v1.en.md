# Native Configuration Adoption and Long-Term Optimization Program v1

[中文](native_view_config_adoption_program_v1.md)

> Review baseline: `2b8a3381fb90ff935ef8de6cb4d8c032147d4b0b`
> Program status: the long-term program is established; its first batch, `NVC-00`, only
> freezes factual judgments, capability limits and the future route.

## 1. Objective

This program does not pursue more page mechanisms. It makes formal business entries use the
most professional native Odoo configuration that the product can already support. For each
entry, establish:

1. what the effective Odoo Action, View, Domain, Context and Search already express;
2. whether the existing contract production chain and generic frontend already deliver that
   fact completely;
3. whether changing configuration in its owning fact layer is sufficient to improve the page;
4. if not, whether the gap is configuration, P0 projection/consumption, or genuinely missing
   P1 business facts and execution.

This program complements the existing
[Native View Contract Capability Closure Program](../native_view_contract/native_view_capability_closure_program_v1.en.md);
it does not build a second mechanism:

| Program | Problem solved | Owner |
| --- | --- | --- |
| `NATIVE-VIEW-CONTRACT-CAPABILITY-CLOSURE` | Whether an existing Odoo capability reaches the contract, renderer and execution without loss | P0 supply closure and P4 evidence |
| `NATIVE-VIEW-CONFIG-01` | How formal business entries first use already carried configuration to improve the page | P1 page facts and product adoption |
| Handoff | When a page needs a capability that P0 does not yet carry, register a stable gap and hand it to the closure program | No parallel mechanism |

A candidate may be marked “configuration only” only when the capability it needs is actually
consumed. A parser accepting an attribute, a field appearing in a contract, or a page opening
is not that proof.

## 2. Scope and Boundary

- Formal Product Layer: a read-only study and adoption plan across P0, P1 and frontend facts;
  this PR itself changes only P4 program governance and documentation.
- Layer Target: existing Odoo configuration facts, existing `smart_core` projection and
  consumption, current P1 page configuration, and registered generic frontend capabilities.
- Standard vs User-Specific: reusable platform and construction-product standard capabilities
  only; no customer-specific preference.
- Why Here: the page-experience ceiling is jointly constrained by native facts, contract
  projection and generic consumption. Each entry must be judged end to end and then changed
  in its owning layer.
- Why Not Elsewhere: this program must not place industry page semantics in P0 or hide a
  configuration/contract gap with a frontend special case.
- Blast Radius: this planning PR adds only documentation and `.agent` program records. Runtime
  impact is zero.

The program does not add contract keys, components, models, Actions, handlers, routes,
renderers, database configuration or platform patches. If an existing capability later proves
insufficient, the gap is recorded with evidence and handed to an existing owning program. A
second presentation mechanism must not be introduced under the name of configuration
optimization.

## 3. Two Configuration Classes

The following labels are audit and evidence categories, not a new runtime protocol.

| Class | Definition | Examples | Required consumer evidence |
| --- | --- | --- | --- |
| `native` | Defined and interpreted by native Odoo | `ir.ui.menu`, `ir.actions.act_window`, `domain`, native `default_*` / `search_default_*` / `group_by`, Search View, native Tree/Form nodes and attributes | Effective Odoo parsing, P0 projection and the custom frontend consumer path |
| `platform_interpreted` | Stored in an Odoo carrier and interpreted by an existing SCE mechanism | `hierarchy_levels`, `hierarchy_scope`, `hierarchy_commands`, `hierarchical_worksheet`, `navigation_groups`, `sheet_domain_tabs`, `column_widths`, `column_precisions` | The owning P0 assembler, contract fields and generic frontend component |

Both classes may be used directly for product development, but they require different proof.
The presence of a native Odoo feature does not prove this product consumes it.
`platform_interpreted` configuration must bind to its current implementation and stable failure
behavior.

## 4. Baseline Factual Judgments

Every conclusion below binds to source or governed baseline files at `2b8a3381f`. These are
source-level facts; they do not replace installed-runtime or browser evidence for an affected
page.

### 4.1 Action, View Set and Context Form a Usable Entry Chain

- `ir.actions.act_window` can define the model, view order, default view, search view, fixed
  domain, context and entry metadata. The Action View Set uses Odoo's effective `action.views`
  as its ordering authority and retains duplicate same-type candidates; see
  `addons/smart_core/core/native_action_view_set.py:105-152`.
- There is no structural obstacle to exposing multiple entries for one model through multiple
  Actions. Entry identity must still come from Action and View facts rather than frontend
  inference from a model name, menu label or text.
- `default_*` values enter create initialization. Defaults from the published native Action
  enter model context, then native `onchange` returns authoritative values; see
  `addons/smart_core/handlers/create_initialization.py:63-85`.
- Entry capabilities such as `create`, `edit`, `delete`, `duplicate` and `no_*` are narrowed from both
  Action and request. If either side prohibits an operation, the merged result remains
  prohibited; see
  `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:120-165`.
  Such flags never widen Odoo ACLs or record rules.
- Context can change the runtime conditions of an existing consumer. A key has no effect if no
  existing method, field or mechanism interprets it. Passing a key cannot create approval,
  calculation, state transition or cross-model write behavior.
- Action `target` is parsed and carried, but popup, new-page, route or other final behavior
  must be verified for the real entry. Action `help` exists in some Action projections and
  Action `limit` has multiple sources; the presence of parsed fields does not prove complete
  delivery to every page.

### 4.2 Default Search and Grouping Have Real Consumption Differences

The same `search_default_*` input cannot be promised as one capability across views:

| Consumer | Baseline behavior | Evidence |
| --- | --- | --- |
| Ordinary collection assembly | Selects only the first matching default grouping and sets `default`; it does not preserve numeric priority across several groups and does not consume default filters or ordinary field defaults | `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:3217-3261` |
| Analysis query | Sorts multiple default groups by numeric value, supports Search Contract filters and ordinary field defaults, and explicitly rejects unknown defaults | `addons/smart_core/handlers/api_data_aggregate.py:177-218` |
| Explicit page filters, favorites and dynamic expressions | Ordinary pages and analysis do not share one consumption chain | Verify each owning entry and execution path |

An ordinary list that relies on several default groups, a default business filter or a non-group
field default must not be marked “configuration ready” before `NVC-01` closes that evidence.

### 4.3 Relation Domain and Context Have a Dedicated Controlled Interpreter

- Relation-field context and domain are compiled and evaluated on the backend with permission
  and scope checks. They do not send arbitrary Python to the frontend. Only syntax accepted by
  the current compiler and verifier is supported; unknown dependencies, out-of-scope authority
  keys and invalid choices are rejected.
- Saved parents, new drafts, relation search views, filters, grouping and Search Panel each
  have an existing path; see
  `addons/smart_core/core/native_relation_context.py:54-68,176-206` and
  `addons/smart_core/core/native_relation_search.py:49-160`.
- Support for field domain syntax does not make arbitrary dynamic business logic configurable.
  Candidate scope, parent dependencies, defaults and opened actions still require a complete
  fact chain.

### 4.4 Hierarchy Browser, Planner and Worksheet Capabilities Are Reusable

- Native Tree views using `js_class="smart_hierarchy_planner"` or
  `js_class="smart_hierarchical_worksheet"` enter existing assembly paths. The assembler reads
  hierarchy and worksheet configuration from Action Context. Invalid or incomplete
  configuration returns stable `reason_code` values instead of letting the frontend guess; see
  `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py:1273-1843`.
- Existing capabilities include hierarchy binding, code and label fields, expansion depth,
  paging, object commands, create hints, columns, detail tabs, widths, precision, order,
  navigation groups and data scopes.
- The current BOQ Action already consumes `sheet_domain_tabs`, precision, navigation groups
  and detail tabs; see
  `addons/smart_construction_core/views/core/boq_views.xml:352-421`. This is evidence of an
  existing product configuration, not a proposal for a new mechanism.
- The ordinary-contract Tree already has most fields needed for a worksheet, but duplicate
  relation display names, data volume, scope switching and handling actions still require
  `NVC-01` and `NVC-02` review.

### 4.5 Known Limits Are Admission Conditions

| Limit | Verified source fact | Product constraint |
| --- | --- | --- |
| Equal display-name groups merge | `hierarchicalWorksheetDataSource.ts:196-230` builds group paths from display text and does not include relation record ID | Distinct relation records with the same display name can merge. Resolve stable identity before broad adoption; do not describe display merging as demonstrated authorization bypass |
| Scope is replaced as a whole | A selected `sheet_domain_tabs` domain replaces the worksheet default domain; see `page_assembler.py:1808-1823` and `hierarchicalWorksheetDomainTabs.ts:28-32`. `hierarchy_scope` also forms a replacement collection set by field value | Every switchable scope must be complete and explicitly include required fixed business conditions. Do not assume the original Action Domain is combined automatically |
| Inline editing is model-specific | `HierarchicalWorksheet.vue:420-429` permits inline patch editing only for the BOQ model | General worksheet navigation, tables and details are reusable, but arbitrary inline editing is not an existing generic capability |
| Default grouping/filter behavior differs | Ordinary lists and analysis queries consume these inputs differently | Select the correct view and verify the matching consumer |
| View attributes do not prove end-to-end support | Tree/Form parsers recognize several attributes while individual renderers may consume subsets | Record column sums, decoration, conditional column visibility, inline edit, multi-edit, widgets and complex views by capability atom |
| Context does not create logic | An uninterpreted key has no persistence or server execution meaning | Do not use Context to wish for approval, generation, state transition or calculation |

### 4.6 The Formal Entry Inventory Has One Count Discrepancy to Resolve

The governed formal menu policy declares `144` formal entries for the standard product; see
`scripts/verify/baselines/formal_business_product_menu_policy_v1.json:29-35`.
At the same baseline, `docs/product/frontend_business_entry_acceptance_v1.csv` contains only
`143` data rows.

The later 144-entry review must enumerate and reconcile against the governed menu policy. It
cannot treat the current CSV as a complete 144-row list. This is a P4 inventory consistency
issue and does not change runtime product facts.

## 5. Configuration-First Adoption Rules

For each page-optimization request:

1. use the effective native Odoo View for structure, fields, buttons and state presentation;
2. then adjust Action, fixed Domain and native Context for entry identity, default scope and
   defaults;
3. then adjust Search View and search Context for search, filtering, grouping and order;
4. then reuse already carried hierarchy browser/planner, worksheet, Pivot and Graph
   configuration;
5. only when those paths have a reproducible gap, register a precise gap in its owning layer;
6. only after that consider a new generic frontend capability;
7. add models and execution capability only for genuinely missing business facts,
   calculations, validation or state transitions.

The first four levels are the main route for ordinary product-page optimization in this
program. Each candidate records:

- formal entry, model, Action, effective View Set and Search View;
- `native` or `platform_interpreted` configuration class;
- current fixed Domain, entry Context, switchable scopes and their composition semantics;
- business states, handling actions, create/edit/delete range and permission boundary;
- current consumer state for the target view type, data volume and grouping stability;
- expected page behavior, unchanged business outcomes and verification entry.

Configuration may narrow visible capability and reuse existing authorization; it must not widen
ACL, record rules, field permission or business eligibility. Equal names, labels or field copy
never establish stable business identity.

## 6. Long-Term Batch Route

| Batch | Single objective | Exit condition |
| --- | --- | --- |
| `NVC-00` | Freeze factual judgments, limits and the long-term route | This bilingual program, long-term goal and concrete future batches exist; no runtime changes |
| `NVC-01` | Establish the native-configuration adoption matrix | Every Action, View, Domain, Context, Search, Field and Button item has native fact, configuration class, real consumer, terminal state, prerequisite and evidence; new gaps go to the existing closure program |
| `NVC-02` | Establish the configuration opportunity inventory for 144 formal entries | Enumerate from the governed menu policy and reconcile the current 143-row acceptance table; each entry records candidate views, configuration, dependencies, risks, data volume and non-configurable items; opening a page is not an opportunity verdict |
| `NVC-03` | Converge real contract and consumption gaps | Register only items with existing native facts, explicit business demand and reproducible execution difference; assign them to P0, P1 or P4 and state attempted native configuration |
| `NVC-04` | Complete a small configuration-first pilot set | Select three to five formal entries of distinct page types that do not depend on known blocked capabilities; change only owning fact configuration and verify effective facts, final contract, affected behavior and unchanged permissions |
| `NVC-05` | Replicate by page archetype and review continuously | Reach adoption conclusions for hierarchy master data, handling worksheets, ordinary lists/boards and analysis reports; route blocked archetypes to capability closure instead of leaving them indefinitely unclassified |

`NVC-01` through `NVC-03` are the three required deliverables of the next read-only audit.
`NVC-04` begins only after those three yield an actionable conclusion. This PR does not claim
that any business entry has passed installed-runtime or browser verification.

## 7. Priority Evaluation Areas

The following table orders future evidence; it is not an implementation promise:

| Area | Existing path to evaluate first | Required questions |
| --- | --- | --- |
| Cost/accounting subject master data | Hierarchy browser or planner | Actual parent relation, code/label, sibling uniqueness, and whether existing create/edit actions are carried |
| Project ledger | Native Tree/Form/Kanban and Search View | Whether default grouping, empty state, card primary fields and handling actions come from effective views |
| Contract, settlement, payment, invoice and purchase | Existing worksheet or navigation grouping | Whether relation grouping relies on display names, whether tab domains are complete, whether data volume fits worksheet loading, and whether inline editing is being overpromised |
| Fund and operating reports | Registered Pivot/Graph and analysis execution | Whether current dimensions, measures, default layout, filters and drilldown come from existing native analysis facts |
| Material and similar catalogues | Hierarchy browser plus collection detail | Whether relation direction, scope, volume and common maintenance actions agree |
| Calendar, Gantt and special widgets | Native View plus existing renderer status | When no renderer is ready, classify this as a capability-closure item, not a configuration-only optimization |

## 8. Future Verification

Configuration-first adoption does not weaken verification. Each adopted page answers four
questions:

1. What are the effective Odoo Action, View, Search, Domain, Context and permission facts?
2. Does the existing contract producer carry those facts completely?
3. Does the generic frontend actually present and execute the contract, and fail explicitly when
   required semantics are missing?
4. Do readable and executable data scopes remain unchanged, with writes and readback preserving
   existing business rules?

Verification follows the affected entry and representative scenarios. This program does not
need to become a full browser inventory. A new capability combination, mechanism change or
unproven dependency widens only the unproven scope. A file existing, a selector appearing, a
parser accepting an attribute or a successful build is not adoption proof by itself.

## 9. Completion and Rollback

The long-term program is complete when:

- every one of the 144 formal entries has a configuration-adoption conclusion from one
  authoritative source;
- every enabled native or existing-extension configuration traces to a real consumer and
  affected-page evidence;
- issues solvable through configuration no longer create dedicated pages, synonymous
  configuration or frontend special cases;
- every genuine gap that configuration cannot solve enters an owning existing program without
  silent degradation;
- configuration optimization preserves business outcomes, authorization scope and readback.

This planning PR contains only documentation and `.agent` program records. Rollback removes
this goal, run, active-run binding and bilingual program documents. No database, runtime
configuration or product behavior needs restoration.
