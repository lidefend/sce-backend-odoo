# INIT-DATA-04C approval reviewer guard

Baseline: `4ed02411ca8d52acb9815d4d527372f8ee625b0b`.
Candidate: `feature/init-data-approval-review-safety-20261216`.

## Product responsibility

This is the first slice on one continuing initialization-data approval-safety
branch. It closes G-004 only: a matching enabled approval step without an active
reviewer must fail before any `tier.review` is created.

## Formal layer declaration

- Formal Product Layer: P1 construction industry standard product, with P4 evidence generation.
- Layer Target: shared approval submission guard in `tier.validation`; derived approval audit.
- Module: `smart_construction_core`; existing `init_data_04c` audit tooling.
- Standard vs User-Specific: enterprise standard product fact.
- Why Here: all construction business models using tier validation share this submission path, and the gap affects every enabled approval policy.
- Why Not Elsewhere: OCA and native Odoo source is read-only; frontend cannot derive approval readiness; persistent role, ACL, company-filter and policy-default changes are outside G-004.
- Blast Radius: enabled or future approval submissions whose matched step has no active reviewer; no default policy, role, ACL, view or schema change.

## Acceptance

- Empty active reviewer group raises a user-facing error before review creation.
- An active reviewer preserves the positive submission path.
- The sole product fact selector proves both paths on a freshly installed database.
- The isolated approval runtime audit records empty rejection, zero persisted
  reviews, active acceptance, rollback and disposable-database cleanup.
- G-004 closes only when every runtime fact is verified; all other gaps stay open.

## Excluded scope

No default approval policy is enabled. G-002, G-003, G-005 and G-007 through G-010
remain open. No role, ACL, company-scope reviewer rule, self-approval rule,
OCA/native source, frontend, persistent migration, deployment or user acceptance is
changed.

## Validation responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact identity | required | Git identity and agent run ledger | clean baseline and branch binding |
| static/pure audit | required | `make verify.init_data.approval_audit.unit` | complete and invalid runtime-proof counterexamples |
| generated audit reconciliation | required | `make verify.init_data.approval_audit.static` | keep G-004 open without complete runtime proof |
| governed product fact closure | required | `make verify.product.fact_closure.orm` | sole selector plus installation and installed-to-contract obligations |
| isolated runtime audit | required | `make verify.init_data.approval_audit.runtime` | empty rejection, active acceptance, rollback and database removal |
| affected module baseline | excluded | not applicable | highest-priority product rule forbids ORM selectors beyond the sole product fact selector |
| frontend | excluded | not applicable | no frontend or contract declaration changes |
| remote integration | required | exact-head required PR CI | exact candidate and current target base |
| scheduled release | excluded | not applicable | PR integration is not release qualification |

## Execution log

- Reused the continuing initialization-data worktree and product branch based on
  current main `4ed02411ca8d52acb9815d4d527372f8ee625b0b`; no new worktree was created.
- Registered the bounded P1/P4 objective before product edits.
- Extended the shared `tier.validation` preparation hook so every matching group
  step checks for at least one active reviewer before OCA creates any
  `tier.review`.
- Added the negative empty-group path and positive active-reviewer path to the
  sole product fact selector. All synthetic policy, project, reviewer membership
  and review records run inside a savepoint that is rolled back.
- Extended the disposable standard-install audit with the same negative, positive,
  no-review and rollback facts. G-004 closes only when all facts are verified and
  the disposable database has been removed.
- Regenerated the approval audit and complexity reports after the source change.

## Installed and runtime facts

| Fact | Result |
| --- | ---: |
| Empty active reviewer group | rejected before review creation |
| Reviews persisted after rejection | 0 |
| Active reviewer assigned | positive review created |
| Active reviewers on positive review | 1 |
| Synthetic fixture rollback | restored |
| Disposable approval-audit database | `sc_init_std_0d11f7317c38`, identity matched, cleanup `removed` |
| Approval gaps closed | 5 |
| Approval gaps still open | 7 |

## Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make verify.product.fact_closure.orm`; exactly one selector, `database_installation` and `installed_facts_to_generated_contract`; empty-group rejection, active-reviewer positive path and rollback verified | PASS, 1 |
| Approval audit unit | `make verify.init_data.approval_audit.unit`; includes missing, persisted-review, inactive-reviewer, failed-rollback and uncleaned-runtime counterexamples for G-004 | PASS, 17 |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; empty rejection, active acceptance, zero rejected reviews and rollback verified; disposable database removed | PASS, 1 probe |
| Generated audit verification | `make verify.init_data.approval_audit.static` | PASS, 17 |
| Generated reports | `make ci.generated_evidence.preflight` | PASS, 18 |
| Incremental iteration | `make ci.local.iteration` | PASS |

The affected module baseline is intentionally excluded because the repository's
highest-priority product rule forbids ORM selectors beyond the sole product fact
selector. No browser, persistent migration, deployment or release qualification was
selected.

## Completion status

| Dimension | Status |
| --- | --- |
| Batch acceptance | Implemented; scoped local verification passed; independent review pending |
| Mainline integration | Not started |
| Deployment | Not run |
| User acceptance | Not started |
