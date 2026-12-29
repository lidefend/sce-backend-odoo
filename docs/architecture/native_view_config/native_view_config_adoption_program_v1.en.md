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

### 4.6 Formal Entry Count Is Closed; Policy and Acceptance Fields Still Need Reconciliation

At baseline, `make verify.frontend.business_entry.matrix.universe` reports:

| Entry type | Count | Source |
| --- | ---: | --- |
| Action-backed entries | 143 | `docs/product/frontend_business_entry_acceptance_v1.csv` |
| Independent scene entry, role home | 1 | `config/frontend/role_surface_exposure_declarations_v1.json` |
| Formal entry total | **144** | Matches `formal_business_product_menu_policy_v1.json` |
| Missing, duplicate or extra entries | 0 | `verify.frontend.business_entry.matrix.universe` |

The earlier judgment that the policy had 144 entries while the acceptance table was missing a
144th row is therefore incorrect and withdrawn. The CSV intentionally contains only the 143
Action entries. Role home is carried by an independent Scene entry and belongs to the same
144-unit universe. No artificial 144th Action row is needed.

A closed count does not prove entry facts agree. Comparing governed policy `menu_groups` with
the acceptance CSV still finds:

| Policy-to-acceptance difference | Count | Current subjects |
| --- | ---: | --- |
| Different Action identity | 1 | `menu_sc_product_scenario_business_config`: policy declares `action_sc_product_scenario_business_scope`, while the acceptance table records `action_sc_product_scenario` |
| Different menu name | 3 | project dashboard/project kanban, system users/personnel records, enterprise settings/enterprise initialization |
| Different center | 5 | supplier record, partner blacklist, material inbound, material outbound, material return: policy assigns supply-chain/resources center while acceptance records project center |
| Different model | 0 | None |

Each difference must be checked against the formal menu policy, acceptance table and effective
runtime fact. Equal totals of 144 do not prove the same page delegates, handling actions,
permission scope or display labels.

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

Page optimization also needs an explicit user-handling benefit, such as fewer entry choices,
less repeated filtering, a clearer current-work scope or a shorter common handling path. If
current native configuration is already correct, a changed view increases comprehension or
operating cost, or user-task benefit cannot be demonstrated, **retaining the current state is a
valid review conclusion**. Configuration opportunity cannot be counted merely by replacing one
view with another.

## 6. Long-Term Batch Route

| Batch | Single objective | Exit condition |
| --- | --- | --- |
| `NVC-00` | Freeze overall direction, limits and entry facts | Correct the count judgment, record field differences inside the 144-entry universe and preserve the read-only audit boundary; no runtime change |
| `NVC-01` | Establish the native-configuration capability matrix | Trace every capability through declaration, contract, presentation, execution and evidence; record first-loss location, prerequisites and terminal state without creating a parallel mechanism here |
| `NVC-02` | Establish the configuration opportunity inventory for 144 formal entries | State user-handling benefit, optimization value, candidate configuration route, dependencies, risks and retain-status-quo conditions for every entry; replacing a view is not sufficient |
| `NVC-03` | Establish the proven capability-gap ledger | Register only existing native facts, explicit business demand and reproducible consumption differences; state first-loss location, owner, attempted native configuration and retest conditions |
| `NVC-04` | Complete three to five representative configuration pilots | Demonstrate improved user handling while business results, write/readback and permission scope stay unchanged; retaining current state must remain an acceptable verdict |
| `NVC-05` | Replicate in batches by page type | Reuse proven common configuration within an accepted page type and verify only candidate differences; do not force adoption for underperforming or low-benefit types |

`NVC-01` through `NVC-03` are the three required deliverables of the next read-only audit.
`NVC-04` begins only after those three yield an actionable conclusion. This PR does not claim
that any business entry has passed installed-runtime or browser verification.

The three read-only `NATIVE-VIEW-CONFIG-01A` outputs are the
[audit entry](../../audit/native-view-config-01/README.md),
[native configuration capability matrix](../../audit/native-view-config-01/native_configuration_capability_matrix_v1.md),
[144-entry configuration opportunity inventory](../../audit/native-view-config-01/formal_entry_configuration_opportunities_144_v1.csv),
and
[proven contract and consumption gap ledger](../../audit/native-view-config-01/proven_contract_consumption_gap_ledger_v1.md).

### 6.1 Business Information Presentation and Formal Document Output Extension

The configuration-adoption route remains `NVC-00` through `NVC-05`. This program also extends
to two expressions of the same business facts, without building another read-only form engine
or PDF layout system:

| Batch | Single objective | Exit condition |
| --- | --- | --- |
| `NVC-FORM-01` | Audit the native-capability closure for read-only detail | Trace entry presentation intent, native View declarations, Contract V2, the generic frontend and executable actions; record the first lost fact and separate display mode from permission readonly |
| `NVC-FORM-02` | Complete presentation pilots for project initiation, contract management and payment requests | Prefer native Form View and existing contract consumption; close a missing generic capability in its owning layer instead of creating a business-specific detail page |
| `NVC-PRINT-01` | Audit the complete native QWeb Report chain | Inventory installed `ir.actions.report`, and verify view bindings, action semantics, Contract V2, controlled execution, file delivery, paper and PDF runtime, and authorization boundaries |
| `NVC-PRINT-02` | Complete a formal payment-request printing loop | Deliver a native QWeb template and report action through Scenes and Contract V2 to preview, download and print, with multi-page Chinese output, consistency and permission counterexamples |

The form command prints the visible native form through the browser, including a draft indication for unsaved changes. It requires no QWeb report. Formal documents require an authorized native print binding and an active QWeb template. Contract V2 carries the action identity, and the server rechecks the record selection before rendering.

These batches extend the existing NVC route and do not replace `NVC-00` through `NVC-05`.
They use the same evidence chain: native declaration → Scene and authorization → Contract V2
→ generic frontend → actual execution and readback. The current source audit is
[Native Business Presentation and Formal Document Output: NVC-FORM/NVC-PRINT source audit](../../ops/iterations/native_business_output_01_source_audit_20261228.md).

## 7. Priority Evaluation Areas

The first studies follow the order below; the table orders future evidence and is not an
implementation promise:

| Area | Existing path to evaluate first | Required questions |
| --- | --- | --- |
| Daily contracts | Native Search, default project grouping, Tree/Form and worksheet | The Action already declares `search_default_group_project` at `general_contract_views.xml:223`; first prove whether that default reaches the effective contract and current collection consumer before proposing a worksheet |
| Income and expense contracts | Existing hierarchical worksheet | Establish reuse limits around equal relation names, complete tab scopes, data volume, detail tabs and handling actions |
| Project ledger | Tree, Kanban and Search composition with default entry | Whether the default entry, card primary fields, grouped search, empty state and handling actions all come from effective Views |
| Tax reports | Pivot, Graph, filters and drilldown | Whether native default dimensions/measures, filters, view switching, drilldown scope and amount semantics come from the current analysis chain |
| Cost subjects | Hierarchy browser or planner | Evaluate after PR #1369 merges as a reuse sample; verify the parent relation, code, permission and create/edit actions first |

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
- the 143 Action entries and one independent Scene entry are always reconciled in the same
  144-unit universe, with an explicit disposition for field differences;
- every enabled native or existing-extension configuration traces to a real consumer and
  affected-page evidence;
- issues solvable through configuration no longer create dedicated pages, synonymous
  configuration or frontend special cases;
- every genuine gap that configuration cannot solve enters an owning existing program without
  silent degradation;
- configuration optimization proves user-handling benefit and preserves business outcomes,
  authorization scope and readback; retaining current state is allowed when benefit is absent.

This planning PR contains only documentation and `.agent` program records. Rollback removes
this goal, run, active-run binding and bilingual program documents. No database, runtime
configuration or product behavior needs restoration.
