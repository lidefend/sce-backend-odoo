# Smart Construction 产品验证责任架构 V1

Status: FROZEN — unique validation responsibility architecture

Formal product layer: P4 engineering governance

Applies to: Local, PR, Candidate, Release and platform-upgrade validation

## 1. Product architecture premise

The delivered product is:

**Odoo native capabilities + construction-industry business models + platform
contract production + the custom frontend contract consumer.**

The product must therefore prove the five responsibilities it owns:

1. Read effective Odoo facts correctly.
2. Express tenant configuration and industry business rules correctly.
3. Produce Contract V2 correctly.
4. Consume and execute the contract correctly in the frontend.
5. Let a real user complete work under the correct identity, permission and
   business state.

Odoo owns installation, upgrade, ORM primitives, transactions, native
Menu/Action/View mechanics and native ACL execution. The product does not
re-prove those platform mechanisms in ordinary product validation.

## 2. Validation responsibility

The validation target is:

```text
V = B + Delta + R
```

- `B`: Owned Logic common baseline.
- `Delta`: product logic actually affected by the current candidate.
- `R`: explicit risk obligations such as authorization combinations, state
  transitions, migrations or a selected delivery acceptance.

This is a responsibility union, not a requirement to execute every target.
Each obligation resolves to one of:

- `RUN`: required for this identity and candidate.
- `REUSE`: an unchanged input and valid evidence identity cover it.
- `SKIP`: proven not applicable.
- `BLOCK`: mapping, identity or evidence is incomplete.

`SKIP` is not the default for product logic. It requires a recorded reason.

## 3. Validation layers

### L1: product logic

Proves facts and decisions produced by this repository:

- configuration interpretation;
- Scene identity and native Action/View mapping;
- Contract V2 structure and semantics;
- field, relation and action projection;
- business calculations, state transitions and validation;
- permission and business-state decision expression;
- frontend decoder, renderer, action and state interpretation;
- validation selectors and workflow contracts.

### L2: end-to-end contract

Proves production and consumption agree over the production path:

- installed-ready database and candidate backend runtime;
- production Odoo fact resolution;
- production Contract V2 generation;
- frontend decoding, rendering and action dispatch;
- no fixture-only truth path or test-owned parallel resolver.

The expected result must be independently derived from effective facts,
declarations or reviewed examples. It cannot be inferred from the contract under
test.

### L3: business completion

Proves a user can complete work with real identity and business state:

- enterprise and organization initialization;
- user authorization and denial paths;
- project, contract, payment and approval loops;
- cross-company isolation;
- history, audit and readback.

L3 is mandatory for Candidate/Release or an explicitly selected delivery version.
It is not replaced by the Owned Logic baseline.

### Platform dependency

Odoo installation, upgrade, ORM, transaction, native Menu/Action/View and native
ACL execution are platform prerequisites. They run as prerequisites or
platform-upgrade audits. Their success is not product evidence, and their
failure is not converted into an Odoo regression suite added to every PR.

## 4. Answers to the three scope questions

### 4.1 What was the old system unnecessarily re-proving?

- Generic module ORM selected only because a path belongs to an addon.
- Module installation and upgrade treated as product test obligations.
- Native ACL CSV execution treated as proof of the product's authorization
  decision.
- Native Menu/Action/View mechanism parsing re-proven when the product actually
  needs to prove fact selection, projection and consumption.
- Full browser matrices used as the default response to every frontend change.
- Candidate/Release full module suites being treated as the only trustworthy
  product acceptance.
- Fixed test counts or fixed target counts being used as a proxy for complete
  product responsibility.

### 4.2 What must remain product logic?

- Reading installed facts and rejecting missing or ambiguous facts.
- Interpreting configuration into product semantics.
- Scene-to-Action/View/target mapping and subject identity.
- Contract V2 producer, schema, lifecycle, publication and dispatch.
- Field, action, relation, visibility and permission projection.
- Custom authorization decisions, including allow and deny outcomes.
- Custom approval states, transitions, calculations and validations.
- Frontend contract decoder, renderer, state and action executor.
- Login -> `system.init` -> `ui.contract` startup-chain consumption.
- Business completion and readback.
- The selector and evidence logic that decides what product responsibility is
  affected.

### 4.3 What does the common baseline cover, and what remains additional?

The current proposed baseline responsibilities are:

| Channel | Coverage |
| --- | --- |
| Backend | Contract lifecycle, fact-to-contract producer, node/component validation, navigation/Scene dispatch, shell compilation, runtime contract revalidation, workflow action semantics |
| Frontend | Contract basis, shape projection, runtime policy, Scene entry, lint and strict type checking |
| Tooling | Workflow/release contract, selector/evidence logic and baseline integrity |

The source of truth is
`config/ci/owned_logic_validation_baseline_v1.json`. Target counts are not the
architecture.

The baseline does not automatically cover:

- a changed business approval or state machine;
- a changed permission-combination decision;
- a changed company/context rule;
- a changed amount calculation or business validation;
- a changed frontend page/component behavior outside shared consumers;
- a new Scene mapping or native Action/View selection rule;
- a changed business journey or cross-company authorization boundary;
- a migration or historical-data repair.

Those require `Delta` or `R` assertions selected through the responsibility
matrix.

## 5. Responsibility matrix

| Change responsibility | Required product proof | Platform proof |
| --- | --- | --- |
| Native field label or ordinary field declaration | Contract field projection plus frontend display when consumed | None by default |
| Native Many2one/One2many declaration | Relationship contract projection and relation consumption when used | None by default |
| Native ACL/element config data | Installed-fact readback and product projection where applicable | Native ACL execution not re-proven |
| Scene declaration or target mapping | Scene identity, native target resolution and entry consumption | Native Action/View mechanism not re-proven |
| Contract Producer/schema | Producer, schema, examples and affected consumers | None |
| Custom approval/state rule | Legal and illegal transitions plus readback | None |
| Custom amount/validation rule | Representative calculations, boundaries and failure paths | None |
| Product permission decision | Allowed and denied role/business-state paths | Native ACL primitive not re-proven |
| Frontend decoder/renderer/action | Contract consumption, presentation and real dispatch | None |
| Shared startup/navigation runtime | Startup chain, route authority and representative journey | None |
| CI/evidence selector | Selector unit, workflow contract and exact identity | None |
| Odoo installation mechanism change | Platform-upgrade/install audit | Required |
| Odoo-native adapter compatibility change | Affected adapter contract and runtime readback | Affected compatibility专项 |

## 6. Lane responsibility

### Local iteration

Executes product logic for the current candidate. It may reuse unchanged
evidence. It does not run full module ORM, a browser matrix or Odoo mechanism
proof merely because files are located in an addon.

### Ordinary PR

Executes `B + Delta + R` for the exact PR head against the current base. Product
logic changes retain their affected assertions. Platform prerequisites must be
installed-ready, but platform mechanism success is not counted as product proof.

### Candidate

Executes the ordinary product responsibility plus the selected candidate
acceptance scope. Representative L2/L3 work is required; unrelated module ORM is
not.

### Scheduled/operator Release

Executes current-main release qualification, including selected L3 business
completion and exact release evidence. It is distinct from PR integration and
does not authorize deployment automatically.

## 7. Evidence and failure routing

- Wrong configured fact: fix the configuration owner.
- Correct fact but wrong contract: fix the producer/dispatch mechanism.
- Correct contract but wrong presentation or action: fix the frontend consumer.
- Wrong custom business rule or state decision: fix P1/P2 business logic and
  validate the affected decision.
- Odoo-native runtime failure: classify as platform prerequisite/platform
  defect outside ordinary product validation.
- Test-owned assumption, resolver or fixture error: classify as validation-tool
  defect.

Evidence must bind:

```text
exact candidate identity
+ installed-ready database/runtime identity
+ independent expected facts
+ actual generated/consumed result
+ observed user/business outcome when L3 applies
```

## 8. Migration and PR handling

- V1: inventory duplicated platform proof and genuine product assertions.
- V2: derive affected product responsibility from change impact.
- V3: reuse evidence only when inputs, environment, fixture and assertions match.
- V4: Local/PR/Release consume the same decision rules while retaining distinct
  acceptance duties.
- V5: retire old mechanisms only after responsibility coverage and rollback are
  proven.

PR #1144 remains the Scene / Contract V2 product candidate. Validation
governance must be reviewed and integrated independently. Until this
architecture is frozen, no workflow expansion, merge or deployment is claimed.

## 9. Frozen decision

The owner has frozen this V1 as the unique validation responsibility
architecture. The frozen decisions are:

1. the five product responsibilities;
2. the L1/L2/L3 and platform-dependency boundary;
3. `V = B + Delta + R` and `RUN/REUSE/SKIP/BLOCK`;
4. the responsibility matrix categories;
5. Candidate/Release retaining L2/L3 acceptance without full-platform ORM.

Future changes to this architecture require a separate owner-approved
architecture-change proposal with impact, migration and rollback.
