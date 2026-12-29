# NATIVE-VIEW-CONFIG-01A read-only audit

## Identity and boundary

- Program goal: `NATIVE-VIEW-CONFIG-01`
- Batch goal: `NATIVE-VIEW-CONFIG-01A`
- Branch: `audit/native-view-config-01a-20261225`
- Baseline: merged main `97f673f55221597905c7c6ca781725f5cfec93b0`
- Formal Product Layer: P4 read-only audit over P0/P1/frontend facts
- Blast Radius: audit documents and `.agent` program records only

This batch changes no product source, contract, XML, runtime configuration, database or
deployment. It does not add a mechanism and does not run ORM, module upgrades or browser
inventories.

## Closeout carried by this branch

PR #1370 was independently approved and squash-merged at
`97f673f55221597905c7c6ca781725f5cfec93b0`. The long-term program remains
`NATIVE-VIEW-CONFIG-01`; the one-off NVC-00 planning record is archived as completed under
`NATIVE-VIEW-CONFIG-00`.

## Deliverables

### Native configuration capability matrix

`docs/audit/native-view-config-01/native_configuration_capability_matrix_v1.md` traces each
capability through native declaration, contract carrier, presentation, execution/readback and
evidence. It separates ready, conditional, proven-gap and inventory-discrepancy states.

### 144 formal-entry opportunity inventory

`docs/audit/native-view-config-01/formal_entry_configuration_opportunities_144_v1.csv` contains
exactly 144 entries:

- 143 Action entries;
- one independent Scene role-home entry;
- five priority studies;
- thirteen later candidates;
- 126 entries for which evidence is currently insufficient and retaining current state is the
  preferred outcome.

The inventory preserves all source alignment differences: 134 aligned, one Action difference,
three label differences, five center differences and one Scene-only unit. It does not create a
144th Action row.

### Proven gap ledger

`docs/audit/native-view-config-01/proven_contract_consumption_gap_ledger_v1.md` admits two
gaps:

1. ordinary collection assembly does not consume Action default business filters and does not
   preserve numeric ordering for multiple default groups in the same way as analysis;
2. worksheet relation navigation groups by display text, so distinct relation IDs with the
   same display name can merge.

Both include native fact, business use, source-observed first loss, owning layer and retest
conditions. Other boundaries are explicitly kept out of the proven-gap set until demand or a
realized consumer loss is demonstrated.

## Priority study results

- Daily contract: Search View and Action already declare `group_project` /
  `search_default_group_project`. The ordinary assembler has a matching single-group path, but
  final runtime adoption is not claimed by this batch. A worksheet is not justified until that
  path and user benefit are proven.
- Income and expense contracts: both already use the existing hierarchical worksheet. Reuse is
  conditional on stable relation identity; the display-name grouping gap directly affects
  project and partner navigation.
- Project ledger: source binds Tree, Form and Kanban views to the Action, while the current
  entry matrix records only Tree/Form. This is an evidence discrepancy to resolve before
  claiming a configuration improvement.
- Tax report: Action binds Pivot, Graph, Tree and Form; renderer registry marks Pivot/Graph
  ready, while the entry matrix records readable fallback. This is an inventory discrepancy,
  not a proven code gap.
- Cost subjects remain deferred until PR #1369 merges.

## Validation

Only these offline targeted checks are required and have passed:

- `make verify.docs.links`: 6 tests, log `.runtime/native-view-config-01a-docs-links.log`;
- `make verify.frontend.business_entry.matrix.universe`: 6 tests, reports
  `scenario_pages=144`, `matrix_action_rows=143`, `scene_rows=1`, no missing/duplicate/extra,
  log `.runtime/native-view-config-01a-entry-universe.log`;
- `make verify.agent.ledger.unit`: 18 tests, log
  `.runtime/native-view-config-01a-agent-ledger.log`.

The opportunity CSV was also checked against the governed policy universe: 144 rows, 144 unique
menu XMLIDs, zero missing, zero extra; priority counts are 5/13/126 and alignment counts are
134 aligned plus 1 Action, 3 label, 5 center and 1 Scene-only unit.

Remote exact-head checks remain pending until this branch is published. No product runtime,
mainline release or deployment status is claimed.

Rollback is reverting this audit branch. No runtime state or database requires recovery.
