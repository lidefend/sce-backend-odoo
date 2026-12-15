# INIT-DATA-04C-02A approval initialization convergence

Baseline: `6a09992ea248ca2ce9a69bd3f82028d6dbca878c`.
Candidate: `feature/init-data-04c-02a-approval-defaults`, initially clean at the baseline.

## Product responsibility

This batch changes only the enterprise-standard approval initialization facts. A fresh
installation must provide fifteen disabled and directly configurable policies, each with
one suggested step and stable XMLID. XML is the sole first-install source. The existing
approval policy, step and Tier Validation mechanisms remain responsible for execution,
company scope, business state transitions and professional validation.

Closed audit gaps are limited to G-006 (duplicate initialization sources), G-011
(misleading approval-scope display names) and G-012 (upgrade-time policy-name overwrite).
The other nine approval gaps remain open.

## Validation responsibility

| Layer | Responsibility | Entry |
| --- | --- | --- |
| L0 identity | Exact baseline, branch and explicit dirty scope | Git and run ledger checks |
| L1 static / pure | XML structure, removed template consumers, audit unit and generated-evidence checks | Affected registered checks and `make ci.local.iteration` |
| L2 targeted | Approval initialization parser, role guard alignment, workflow action semantics and repository governance units | Registered audit/governance targets |
| L3 governed product runtime | Fresh XML installation and exact installed-fact reconciliation | `make verify.product.fact_closure.orm` |
| Initialization audit | Static source inventory reconciled with the exact isolated database readback | Approval audit static and runtime targets |
| Remote integration | Four required checks at the exact PR head and current base | Required GitHub PR CI |
| Scheduled release | Not applicable to this PR batch | Excluded |

The sole required ORM product entry is
`TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with both
`database_installation` and `installed_facts_to_generated_contract` obligations. No full
module ORM baseline, browser matrix, frontend build or release qualification is selected by
this batch.

## Implementation log

- The independent run and goal are registered against the exact main baseline.
- `approval_policy_seed.xml` remains the sole first-install source for 15 policies and 15
  suggested steps. All policies are active but have `approval_required=False` and
  `mode=none`; each retains its existing approval-group mapping.
- Python user-visible templates, their marker, the install-time delete/recreate method and
  its XML call were removed. The nested upgrade `search/write` was removed so policy names
  are only direct first-install fields.
- Approval position display labels and notes now distinguish approval qualifications from
  business roles. No group, role or manager mapping changed.
- Existing policy, scope, initialization and upgrade-rehearsal tests now enable linear
  chains only through explicit fixtures. The sole product fact selector additionally checks
  15 active policies, one stable XMLID step each, 15 inactive definitions, no instances,
  17 labels, no template markers, and enterprise step preservation across repeated sync.
- R1 adds real non-superuser submissions in the same sole selector. A project material
  plan and a payment request both advance to `approved` with no `tier.review`; the payment
  request creates no payment execution. Missing material lines and a missing payment basis
  still fail and leave draft records unchanged.
- R2 temporarily assigns the exact prefabricated material-plan and payment-request policies
  to the isolated company, resolves them through `get_active_policy()`, and asserts the
  expected company, policy identity, single suggested step, closed state and `mode=none`
  before executing those same submissions. The outer savepoint restores the original
  shared/company ownership after the check.
- R1 also reopens the same prefabricated payment policy and verifies the original Tier
  Definition identity through enabled/single, enabled/linear with a 1000 minimum, repeated
  sync, disabled, and enabled/linear again. Name, order, group, amount, and domain survive.
- The approval audit resolves the same runtime readback without hardcoded pass counts,
  rejects missing XMLIDs or archived default policies, and records only G-006, G-011 and
  G-012 as closed. Its source scan is now path-sorted; the same generated outputs were
  proven byte-identical under forward and reverse filesystem traversal. R2 additionally
  separates valid primary-model `_description` values from inherited-class fallbacks, so
  an extension encountered first can no longer erase the original business name.
  The regenerated evidence restores `资金账户操作单`, `质量问题`, `SC Scene Version`,
  `SC 历史流程实例` and `投标管理`.
- Approval-audit paths are registered against their existing unit/static checks so
  `ci.local.iteration` no longer rejects them as unmapped.

## Installed facts

| Fact | Result |
| --- | ---: |
| Seeded policies | 15 |
| Default-enabled policies | 0 |
| `mode=none` policies | 15 |
| Policies with one suggested step | 15 |
| Effective source steps | 15 |
| Source step XMLIDs present after installation | 15 |
| XMLID-less steps | 0 |
| Python template policies / constants / initializer | 0 / false / false |
| Installed Tier Definitions | 15 |
| Active Tier Definitions | 0 |
| Tier Definition field differences | 0 |
| Inactive orphan Tier Definitions | 0 |
| Initial approval instances | 0 |
| Approval scopes with reconciled labels | 17 |
| Closed gaps | 3 (G-006, G-011, G-012) |
| Remaining open gaps | 9 |

The x2many/admin Form checks which mutate enterprise configuration run inside an isolated
test savepoint and are rolled back. No persistent database migration was performed.

## Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make verify.product.fact_closure.orm`, exactly 1 selector; database `sc_test_fb488017ee0f_b6f62243d497`; obligations `database_installation` and `installed_facts_to_generated_contract`; includes company-owned closed-policy identity, real submission and rule reactivation assertions | PASS |
| Initialization audit runtime | Fresh disposable standard DB `sc_init_std_194868d3707f`; identity matched and cleanup `removed`; source digest `90cadecc5c8019c17a903384daee56c6adb1ec8f41b7e87a6e1de22bc8384da7` (final evidence recomputed against the unchanged installed source) | PASS |
| Approval audit unit | `make verify.init_data.approval_audit.unit`, including filesystem-order independence | 15 PASS |
| Approval generated reconciliation | `make verify.init_data.approval_audit.static` | 15 PASS |
| Audit generation determinism | Normal and reversed `rglob` traversal produced 9/9 identical outputs; all five prior business names restored from primary declarations | PASS |
| Related approval flow unit checks | Expense, settlement, contract, material plan, purchase, payment, material settlement and payment execution methods | 8 PASS |
| Role authority matrix | `make verify.init_data.role_authority_matrix.audit` | PASS |
| Workflow semantics | `make verify.workflow_action_semantics.guard` | 20 PASS |
| Generated evidence | `make ci.generated_evidence.preflight` | 18 PASS |
| Initialization inventory | `make verify.init_data.fact_inventory.static` | 17 PASS |
| Governance units | Review-authority/local-test-runner units plus path-ownership unit | 45 + 33 PASS |
| Verification-lane coverage | Coverage check and 77 Python tests after retiring the now-wired static audit disposition | PASS |
| Incremental iteration | `make ci.local.iteration` | PASS |
| Agent ledger | `make verify.agent.ledger.unit` | PASS |

### R1 validation debt baseline comparison

The five failing methods from the broad pure-unit target were run against clean archives
of Base `6a09992ea248ca2ce9a69bd3f82028d6dbca878c` and the original PR candidate
`19429c7c6e1cb4ae996a4a11d9d87e9d4715906f`:

| Method | Base | Candidate |
| --- | --- | --- |
| `test_policy_sync_includes_disabled_steps_to_revoke_stale_definitions` | `AttributeError: 'dict' object has no attribute 'su'` | identical |
| `test_rental_paid_summary_uses_only_attributed_canonical_posted_totals` | `AttributeError: 'Settlements' object has no attribute 'env'` | identical |
| `test_rental_partial_or_ambiguous_payment_cannot_confirm` | `AttributeError: 'Settlements' object has no attribute 'env'` | identical |
| `test_rental_reversal_reopens_confirmation_without_automatic_repayment` | `AttributeError: 'Settlements' object has no attribute 'env'` | identical |
| `test_rental_settlement_payment_link_cannot_manufacture_paid_fact` | `AttributeError: 'Env' object has no attribute 'su'` | identical |

Both runs executed five tests and returned five identical errors; only temporary paths,
source line numbers shifted by the earlier template removal, and timing differed. This is
registered as independent verification debt and is not expanded into this batch. The eight
selected non-error methods in the same pure-unit file passed.

The full standard/demo initialization ORM audit targets were not re-run: the current
highest-priority repository invariant permits no ORM selector beyond the sole product fact
closure. Their generated source inventory was refreshed; actual installation and audit
readback use the dedicated disposable evidence above. Browser, full module ORM, deployment
and release qualification remain excluded.

## Final archive

Independent R2 review approved the exact reviewed head
`ce5b6d274164b2865c625a4fe370691c97e8a32b`. The four required remote checks
(`public_guard`, `professional_quality_gate`, `frontend_release_gate` and
`merge_policy_gate`) all succeeded on that head against main
`6a09992ea248ca2ce9a69bd3f82028d6dbca878c`.

PR #1270 was squash-merged as
`ce5b04d0f8710d8865409f34e8c63483bb8110af`. The reviewed head tree
`589a11e5344efbe0765d98647b037d83401b7cbd` and merged tree are identical. The daily main
worktree fast-forwarded to the merge commit and is clean.

## Completion status

| Dimension | Status |
| --- | --- |
| Batch acceptance | APPROVED |
| Mainline integration | MERGED via PR #1270 (`ce5b04d0f`, tree matches reviewed head) |
| Deployment | Not run |
| User acceptance | Not started |
