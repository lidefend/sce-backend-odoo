# Project task relation domain Contract V2 repair

## Scope

- Baseline main: `42cdaeef592428e920c3cf54ec87552f280aed4b`
- Branch: `fix/project-task-relation-domain-20261130`
- Formal Product Layer: P0 platform kernel product
- Layer Target: Contract V2 normalized relation domain descriptor and shared form consumer
- Module: `frontend`, `smart_core`

## Current evidence

The real project-task business journey reached a normal editable form and
accepted a title change. Clicking `保存草稿` triggered a contract reload but no
`data.write` request. The page failed with:

```text
ContractGapError
path: relation.domain_expression
owner: P0:smart_core:native_relation_domain
```

The captured post-save contract contains 18 `domainExpression` nodes. Every
wire `domainExpression.raw` inspected equals its paired `domain`, so the defect
is not in those declaration values.

## Validation responsibility

| Gate | State | Reason |
| --- | --- | --- |
| exact base/head identity | required | Bind the repair to current main and the exact candidate. |
| decoded contract replay | required | Replay the real captured payload through the actual decoder/store. |
| focused changed tests | required | Add a regression at the failing shared consumer. |
| frontend lint/type/build | required | Frontend source changes affect the shared Contract V2 consumer. |
| affected browser journey | required | The user-visible task save and workflow actions must be verified after the static/unit gate passes. |
| owning module baseline | excluded unless backend source changes | No backend model, permission, workflow or service change is currently identified. |
| remote required gates | required | Exact-head PR CI owns integration. |
| scheduled release | excluded | No release qualification is requested. |

## Exclusions

- permissions and record rules
- relation option business policy
- project.task model or view redesign
- database schema migration
- production deployment

## Current status

Diagnosis is complete and the owner approved the independent P0 correction.

## Root cause

The failure is in the native `child_ids` subview, not in the top-level
`project.task` form projection.

The subview publishes:

```text
field: project_id
domain: full company/project raw expression
domain_expression: absent
```

The shared frontend cache contributes the compiled shorter form expression for
the same field code. When the subview descriptor is assembled, the raw subview
`domain` replaces the form `domain` while the old `domain_expression` remains.
The resulting descriptor is internally inconsistent:

```text
domainExpression.raw != domain
```

The relation-domain consumer then correctly fails closed at
`relation.domain_expression`.

## Approved correction

The durable correction belongs to P0 `smart_core`: every relation field carried
inside a native subview must include a `domainExpression` compiled from that
exact subview raw domain. The frontend may then merge the full descriptor pair
without inventing an expression or retaining one from a different occurrence.

A project-task special case, exception suppression, or fallback parsing of the
complex expression is not an acceptable correction.

Approved independent P0 correction scope:

```text
addons/smart_core/core/unified_page_contract_v2_assembler.py
addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py
frontend/apps/web/scripts/contract_v2_occurrence_authority_test.ts
```

No backend source was changed in this diagnostic iteration. The temporary
diagnostic-only frontend message was reverted and the registered local.dev
frontend was rebuilt from the baseline source.

## Implemented correction

- Native subview field maps are deep-projected and each declared raw relation
  domain receives its own `domain_expression`.
- Nested subviews use the same projection recursively.
- The source projection is not mutated.
- The frontend regression selects the subview occurrence's compiled expression,
  never a same-named form occurrence, and still fails closed when the expression
  is missing or mismatched.
- The assembled-contract cache identity is re-pinned to `v145`.

## Verification

| Check | Result |
| --- | --- |
| Python mobile/compact Contract V2 suite | passed, 154 tests |
| Frontend occurrence authority regression | passed, 2 cases |
| P0 backend producer unit target | passed, 32 tests |
| Unified Contract V2 assembler guard | passed, sources=4 |
| Full affected `ci.local.iteration` | passed, 17 targets, 340 tests |
| Frontend strict typecheck | passed |
| Real local.dev task save | passed |
| Top-level domain/expression mismatches | 0 across 4 responses |
| Subview domain/expression mismatches | 0 across 4 responses |

The save replay observed `保存成功，已同步最新表单内容。` on
`project.task/156`.

## Separate product finding

The follow-on submit action could not enter through the normal product surface
for `pm1`: all three `project.task` menu entries were denied with
`BUSINESS_SCENARIO_CONFIGURATION_MISSING`. A direct form URL without action/menu
authority then correctly rejected the action. This is outside the current P0
relation-domain correction and must be handled as an independent product
configuration entry batch.
