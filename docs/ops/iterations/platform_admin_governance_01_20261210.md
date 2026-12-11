# PLATFORM-ADMIN-GOVERNANCE-01

## Scope

Read-only audit of platform-administrator identities, system-maintenance
capability, native Odoo administration coverage, execution boundaries and tenant
business-data isolation.

Baseline: `origin/main@12b5938c0c58e5a4dab18d9618ea18bf4fed1111`.

Branch: `audit/platform-admin-governance-01`.

Baseline synchronization: the audit candidate was rebased from
`e7d511a8a9f197fb651df52d31afd51c6fd53aa2` onto current main through
`make workspace.branch.sync-main`. The intervening main change was PR #1199,
which changed native action Scene resolution and its contract tests; it did not
change platform identity, platform-duty, platform-admin ACL, maintenance-access
or cross-tenant execution sources. Source conclusions were rechecked against the
synchronized head and all affected offline checks were rerun.

## Execution Boundary

No product source, database, Group, ACL, Record Rule, environment, credential,
deployment or product PR is changed by this task.

## Progress

- P0-1 identity and authorization evidence: completed source-level audit
- P0-2 native capability inventory: completed source-level audit
- P0-3 existing platform delivery matrix: completed source-level audit
- P0-4 control/system/business-data boundary: completed source-level audit
- P0-5 indirect privilege escalation audit: completed static audit; runtime NOT_VERIFIED
- P0-6 target identity comparison: completed
- P1 remediation plan: completed

## Current findings

- Platform-control identity requires group, declared control database and
  `platform-admin` audience.
- `group_smart_core_admin` does not imply `base.group_system`.
- Platform system administrator and platform operations administrator are not
  separately implemented.
- The ten platform duties are a product/operations entry catalogue, not the full
  native Odoo management surface.
- `maintenance_access` does not grant business-data scope.
- No explicit platform-to-tenant business-data grant plane is implemented; tenant
  configuration administrators may use their own tenant's business data.
- Current source exposes no obvious generic cross-tenant business-record path.
- Indirect escalation through future technical administration is not fully
  guarded.
- Current-head runtime identity, native menus, ACL, action execution and data
  denial are `NOT_VERIFIED`.

## Independent review revision

PR #1200 received an initial material review. The audit-only correction keeps
the original baseline and scope while resolving four findings:

- `R1`: separated the existing Odoo native system-admin group fact from the
  not-implemented controlled technical-recovery role. `base.group_system` and
  the group-membership predicate no longer count as proof of scope limitation,
  expiry, independent approval, reason/audit or no-business-data guarantees.
- `R2`: recorded the `sc.ops.job` responsibility mismatch between read-only
  views/status API and platform-admin ACL `1,1,1,1` plus generic
  `api.data.write`; added `REM-11` for dedicated lifecycle/state protection,
  generic-CRUD denial and positive/negative tests.
- `R3`: recorded that `platform.maintenance_access` projects read and approve
  to the platform duty while decision buttons and APIs accept only the
  independent security administrator; added `REM-12` to bind request, read,
  approve, reject, revoke and expiry to explicit principals.
- `R4`: added `BD-06`, `BD-07`, `REM-11` and `REM-12` so the review findings
  have independent problem IDs, owners, minimum scope and acceptance criteria.

This revision remains governance-only. `AUTO-SCENE-ORCHESTRATION-01` is a
separate architecture track and is not included in this PR.

After owner approval, the published audit branch was synchronized to live main
`c3a766112e5f3b12fae0495eb079821c31297123` through
`make workspace.branch.merge-main` start/finish. No conflict was produced. The
merge commit preserves the two reviewed audit commits; unrelated product files
belong to already-merged main changes and are not part of this audit's owned
diff.

## Outputs

- `docs/audit/platform-admin-governance-01/platform_admin_governance_audit.md`
- `docs/audit/platform-admin-governance-01/platform_admin_identity_matrix.json`
- `docs/audit/platform-admin-governance-01/platform_native_capability_inventory.json`
- `docs/audit/platform-admin-governance-01/platform_tenant_security_boundary_matrix.json`
- `docs/audit/platform-admin-governance-01/platform_privilege_escalation_audit.json`
- `docs/audit/platform-admin-governance-01/platform_admin_remediation_plan.md`

## Handoff

The owner confirmed the proposed architecture boundary on 2026-12-11. The
follow-up is tracked in [REM-01](platform_admin_governance_rem_01_20261211.md).

## Validation notes

- `verify.docs.all` was attempted and failed in the pre-existing
  `verify.identity.architecture.audit.unit` baseline comparison, which reported
  current-main product source drift against its historical read-only baseline
  before evaluating the new audit documents.
- The affected documentation candidate uses the narrower registered
  `verify.docs.links`, `verify.docs.inventory` and
  `verify.docs.product_boundary` checks.

| Check | Result | Evidence |
| --- | --- | --- |
| `verify.platform.duty.contract.unit` | PASS, 43 tests; declared inputs unchanged by current-main sync | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/platform-duty.log` |
| `verify.backend.authority_closure.unit` | PASS, 7 tests; declared inputs unchanged by current-main sync | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/authority-closure.log` |
| `verify.agent.ledger.unit` | PASS, 18 tests | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/agent-ledger-r4.log` |
| `verify.docs.links` | PASS, 5 tests | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/docs-links-r5.log` |
| `verify.docs.inventory` | PASS, 1 document inventory gate, 2938 Markdown files | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/docs-inventory-r5.log` |
| `verify.docs.product_boundary` | PASS, 7 tests | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/docs-product-boundary-r5.log` |
| `verify.docs.all` | FAIL in an earlier pre-sync attempt, unrelated historical identity-audit baseline drift | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/docs.log` |
| `make ci.local.iteration` | PASS after current-main sync and whitespace correction | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/ci-local-iteration-r5.log` |
| PR #1200 review revision checks | See final review-revision validation block below | `.runtime/agent-runs/PLATFORM-ADMIN-GOVERNANCE-01/` |
| Exact-head runtime identity and denial matrix | NOT_VERIFIED, no current runtime target bound | Declared limitation, not a pass |

### Review-revision validation

The review revision is documentation and audit metadata only. Revalidate the
Agent ledger, document links, document inventory, product boundary and affected
platform duty contract. Remote required checks must bind the new PR HEAD; old
HEAD success cannot be reused.

- `verify.platform.duty.contract.unit`: reuse because the duty contract source
  and test inputs are unchanged; the revision only records the observed
  responsibility mismatch and its remediation.
- `verify.agent.ledger.unit`: rerun because run metadata changes.
- `verify.docs.links`, `verify.docs.inventory`,
  `verify.docs.product_boundary`: rerun because audit documents change.
- ORM, browser and deployment checks remain excluded because no product source,
  database, permission or runtime state changes.

## Final state

- Audit source baseline: `12b5938c0c58e5a4dab18d9618ea18bf4fed1111`
- Read-only product-source changes: none
- Database/Group/ACL/Record Rule changes: none
- Product PR: not created
- Deployment: not performed
- Audit mainline integration: PR #1200, merge commit `967618442bda0cc2bfb6fefb102c14fb225742b6`
- Architecture decision gate: owner confirmed on 2026-12-11
- Audit run status: completed
