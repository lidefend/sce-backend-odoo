# Native View Config 01 fact judgment and long-term plan

## Identity and boundary

- Goal: `NATIVE-VIEW-CONFIG-01`
- Completed batch goal: `NATIVE-VIEW-CONFIG-00`
- Completed batch run: `.agent/runs/NATIVE-VIEW-CONFIG-00/run.json`
- Batch: `NVC-00`
- Branch: `audit/native-view-config-01-20261225`
- Exact review baseline: `2b8a3381fb90ff935ef8de6cb4d8c032147d4b0b`
- Formal Product Layer: cross-layer fact judgment, with this PR delivered as P4 governance and
  documentation
- Layer Target: native Odoo configuration, existing P0 projection/consumption, existing P1 page
  configuration and generic frontend capability facts
- Standard vs User-Specific: reusable standard product capability; no customer preference
- Blast Radius: documentation and `.agent` program records only

## Mainline closeout

- Pull request: `#1370`
- Final candidate head: `5b29cf71e2e8cd62ddb8e8e41a4111ede041709b`
- Squash merge commit and current main readback:
  `97f673f55221597905c7c6ca781725f5cfec93b0`
- NVC-00 is archived as completed in `.agent/goals/NATIVE-VIEW-CONFIG-00.yaml`; the
  long-term program remains in `.agent/goals/NATIVE-VIEW-CONFIG-01.yaml`.
- Next read-only batch: `NATIVE-VIEW-CONFIG-01A`.

The planning PR changes no runtime source, contract, XML, configuration, component, model,
handler, route, database, fixture or platform code. It opens no issue-specific frontend
special case and builds no replacement for the existing native-view contract capability
closure program.

## Delivered direction

The bilingual architecture program is:

- `docs/architecture/native_view_config/native_view_config_adoption_program_v1.md`
- `docs/architecture/native_view_config/native_view_config_adoption_program_v1.en.md`

It separates:

1. `native`: configuration defined and interpreted by Odoo;
2. `platform_interpreted`: an Odoo carrier whose semantics are implemented by an existing SCE
   consumer;
3. capability-closure gaps: facts that a product page needs but the existing projection,
   renderer or execution does not carry.

The product route is to exhaust those first two classes before adding a new contract,
component or platform mechanism. The existing
`NATIVE-VIEW-CONTRACT-CAPABILITY-CLOSURE` program remains the destination for proven supply
gaps.

## Source-bound observations

- Odoo Action/View Set and existing create initialization consume native view selection,
  defaults, context and narrowing operation flags.
- Entry operation flags cannot widen ACL or record rules.
- Ordinary collection default grouping consumes only the first matching group and does not
  consume ordinary default filters/field defaults in the same way as the analysis execution
  path.
- Relation field context/domain and relation search have a controlled backend compiler and
  scope checks; arbitrary Python is not handed to the frontend.
- Existing hierarchy browser/planner and worksheet assembly consume the registered extension
  keys and return stable gaps when configuration is invalid.
- The current worksheet grouping implementation constructs paths from display text, so two
  relation IDs with the same display name can merge.
- A worksheet domain tab is a complete replacement scope; callers cannot assume the original
  Action Domain is automatically combined with it.
- Worksheet inline editing is limited to the BOQ line model in the reviewed implementation.
- The 144-entry universe is closed: 143 Action entries in the acceptance CSV plus one independent
  Scene role-home entry. Missing, duplicate and extra entries are all zero. The earlier
  "missing 144th row" judgment is withdrawn.
- Count closure does not prove field parity. Policy-to-acceptance differences are one Action
  identity, three menu names, five centers and zero models.
- Page optimization must demonstrate user-handling benefit. Retaining the current native
  configuration is a valid review conclusion when no benefit is proven.

These are source-level judgments at the exact review baseline. This planning batch performs no
installed-runtime or browser verification and makes no claim about an individual product entry.

## Long-term batches

| Batch | Outcome |
| --- | --- |
| `NVC-00` | Freeze direction, correct entry facts and keep the R1 boundary |
| `NVC-01` | Trace declaration, contract, presentation, execution and evidence for each capability |
| `NVC-02` | Produce the 144-entry opportunity inventory with explicit user-handling value and retain-status-quo conditions |
| `NVC-03` | Produce the proven-gap ledger with first-loss location, owner, attempted configuration and retest conditions |
| `NVC-04` | Prove three to five pilots improve user handling while preserving business results and permissions |
| `NVC-05` | Replicate by page type with precise difference validation |

## R1 independent review correction

The existing offline universe guard produces:

```text
scenario_pages=144
matrix_action_rows=143
scene_rows=1
missing=0
extra=0
```

Comparing governed policy `menu_groups` with the acceptance CSV gives:

| Difference | Count | Subjects requiring authoritative follow-up |
| --- | ---: | --- |
| Action identity | 1 | `menu_sc_product_scenario_business_config` |
| Menu name | 3 | project dashboard, system users, enterprise settings |
| Center | 5 | supplier record, partner blacklist, material inbound, material outbound, material return |
| Model | 0 | — |

The first research set is daily contracts, income/expense contracts, project ledger, tax reports
and cost subjects after PR #1369. For daily contracts, the existing
`search_default_group_project` declaration must first be proven through the effective contract
and collection consumer before a worksheet switch is justified.

## Validation

Validation is recorded through the current run:

- `make verify.docs.links`: passed, `6` tests, log
  `.runtime/native-view-config-r1-documentation-links.log`.
- `make verify.agent.ledger.unit`: passed, `18` tests, log
  `.runtime/native-view-config-r1-agent-ledger.log`.
- `make verify.frontend.business_entry.matrix.universe`: passed, `6` tests; counts are
  `scenario_pages=144`, `matrix_action_rows=143`, `scene_rows=1`, with no missing, duplicate or
  extra entries; log `.runtime/native-view-config-r1-entry-universe.log`.
- `make ci.local.iteration`: after the missing frontend cache was restored, the unified
  selector expanded an `.agent`-only candidate into 19 frontend/backend/governance targets and
  entered an ORM contract producer check. This was outside the explicit factual-planning scope,
  so the owner stopped the process before completion. The interrupted invocation is not used
  as product evidence; the registered affected checks above passed directly.
- Previous candidate `728ecf21118c0aafe5b39d6c8cfebec54e09adcb` had all four required PR checks
  passing. The R1 candidate must rerun those checks on its own exact HEAD before final review.
- runtime/database/browser: excluded because this candidate changes only documentation and
  planning metadata.

Rollback is removal of the planning documents, goal, run and active-run binding. No product
state or environment requires recovery.
