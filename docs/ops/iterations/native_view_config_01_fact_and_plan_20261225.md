# Native View Config 01 fact judgment and long-term plan

## Identity and boundary

- Goal: `NATIVE-VIEW-CONFIG-01`
- Batch: `NVC-00`
- Branch: `audit/native-view-config-01-20261225`
- Exact review baseline: `2b8a3381fb90ff935ef8de6cb4d8c032147d4b0b`
- Formal Product Layer: cross-layer fact judgment, with this PR delivered as P4 governance and
  documentation
- Layer Target: native Odoo configuration, existing P0 projection/consumption, existing P1 page
  configuration and generic frontend capability facts
- Standard vs User-Specific: reusable standard product capability; no customer preference
- Blast Radius: documentation and `.agent` program records only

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
- The governed menu policy declares 144 formal entries, while the corresponding acceptance CSV
  has 143 data rows. This discrepancy must be resolved before the future opportunity inventory
  can claim full 144-entry coverage.

These are source-level judgments at the exact review baseline. This planning batch performs no
installed-runtime or browser verification and makes no claim about an individual product entry.

## Long-term batches

| Batch | Outcome |
| --- | --- |
| `NVC-00` | Establish the factual boundary and long-term route |
| `NVC-01` | Produce the native-configuration adoption matrix and stable gap reasons |
| `NVC-02` | Produce the configuration opportunity inventory for the governed 144 formal entries |
| `NVC-03` | Converge evidence-backed contract/consumption gaps and route them to their owners |
| `NVC-04` | Run a small configuration-first pilot set using only ready capabilities |
| `NVC-05` | Scale by page archetype and review results without adding parallel mechanisms |

## Validation

Validation is recorded through the current run:

- `make verify.docs.links`: passed, `6` tests, log
  `.runtime/native-view-config-documentation-links.log`.
- `make verify.agent.ledger.unit`: passed, `18` tests, log
  `.runtime/native-view-config-agent-ledger.log`.
- `make ci.local.iteration`: after the missing frontend cache was restored, the unified
  selector expanded an `.agent`-only candidate into 19 frontend/backend/governance targets and
  entered an ORM contract producer check. This was outside the explicit factual-planning scope,
  so the owner stopped the process before completion. The interrupted invocation is not used
  as product evidence; the two registered affected checks above passed directly.
- remote: exact-head required PR checks remain required against the current target base and
  are not claimed before publication.
- runtime/database/browser: excluded because this candidate changes only documentation and
  planning metadata.

Rollback is removal of the planning documents, goal, run and active-run binding. No product
state or environment requires recovery.
