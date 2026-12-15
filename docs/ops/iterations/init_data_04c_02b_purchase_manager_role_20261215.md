# INIT-DATA-04C-02B standard purchase manager role

Baseline: `ce5b04d0f8710d8865409f34e8c63483bb8110af`.
Candidate: `feature/init-data-04c-02b-purchase-manager-role`, initially clean at the baseline.

## Product responsibility

This batch adds one standard enterprise role, 采购主管 (`purchase_manager`), to the
product-owned default role catalog. The role reuses the existing
`smart_construction_core.group_sc_cap_purchase_manager` capability group through a
dedicated standard-role identity group. Existing purchase operators and material managers
do not gain purchase approval capability, and no approval policy or approval-group
inheritance changes.

The batch closes only G-001. G-004 and every other registered approval gap remain open.

## Pre-change permission audit

The existing purchase approval capability has this static inheritance chain:

```text
group_sc_cap_purchase_manager
  -> group_sc_cap_purchase_user
  -> group_sc_cap_purchase_read
  -> group_sc_internal_user
  -> purchase.group_purchase_user
  -> purchase.group_purchase_manager
```

The Odoo purchase manager group adds purchase-user and base-user membership only. Neither
this chain nor the purchase capability's direct ACL rows adds stock, finance, accounting,
or system-administration membership. The custom manager ACLs cover purchase requests and
inquiries; purchase-order access continues through the existing purchase capability and
native purchase groups.

Therefore the existing capability group is retained without widening its inheritance.
The new standard-role identity group contributes only the shared project-selection scope
needed by procurement and the existing purchase approval capability.

## Batch boundary

### In scope

- Publish the nineteenth standard enterprise role `purchase_manager`.
- Bind its enterprise identity group to the existing purchase approval capability.
- Prove installed catalog facts, role assignment and revocation, negative separation for
  purchase_user and material_manager, and continued default-disabled purchase approval in
  the sole product fact selector.
- Regenerate the role authority and approval audit evidence without hard-coded counts.

### Excluded

- Existing purchase capability-group inheritance, ACLs, record rules, or model behavior
- Approval-engine changes, enabled default approval, G-004, or later dynamic-approver work
- Frontend runtime, Practice, historical migration, deployment, or automatic merge
- General Odoo ORM suites, full module ORM, and browser matrices

## Validation responsibility

| Layer | Responsibility | Entry |
| --- | --- | --- |
| L0 identity | Exact baseline, branch, and explicit dirty scope | Git and run ledger checks |
| L1 static / pure | Generated product policy, role exposure, and audit reconciliation | Registered role, workflow, and generated-evidence checks |
| L2 targeted | Approval audit units, role authority matrix, and agent ledger | Registered audit/governance targets |
| L3 governed product runtime | Fresh installation plus unique-selector installed-fact reconciliation | `make verify.product.fact_closure.orm` |
| Audit runtime | Disposable standard-database approval/role readback | `make verify.init_data.approval_audit.runtime` |
| Remote integration | Four required checks at the exact PR head and current base | Required GitHub PR CI |
| Scheduled release | Not applicable to this PR batch | Excluded |

The sole required ORM product entry remains
`TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with both
`database_installation` and `installed_facts_to_generated_contract` evidence obligations.

## Implementation log

- The run and goal were registered against the merged 04C-02A mainline.
- Static permission audit confirmed that the existing purchase approval capability group
  does not inherit inventory, finance, accounting, or system-administration groups.
- Added the nineteenth standard role `purchase_manager` (采购主管) to the canonical
  product policy. It binds `group_sc_role_purchase_manager`, which contributes only the
  standard company-project selection scope and the existing
  `group_sc_cap_purchase_manager` capability group.
- The role declares `purchase.approve`, `purchase.operate`, `purchase.view`, and
  `project.view`; its prohibited duties exclude material approval, stock operations,
  payment, accounting, tax, and enterprise configuration. Existing role codes, names,
  responsibilities, capability-group inheritance, approval groups, and purchase policy
  configuration are unchanged. Precedence values after the inserted role were shifted by
  one so relative order remains unchanged.
- Added the role to the existing role lookup/landing projection and the declared frontend
  role-exposure contract. No frontend runtime code changed.
- Kept the purchase approval rule disabled with `mode=none`, its existing manager group,
  and XMLID `approval_step_purchase_order_10`.
- Extended the sole product fact selector to verify the installed role and authority
  snapshot, real purchase-order handling by a purchase manager, absence of purchase
  approval capability on purchase_user and material_manager, successful assignment
  through the existing role-assignment path, and removal of both permission roots after
  revocation.
- The first product-fact attempt failed only because the new assertion expected the
  project capability group list to contain no inherited project-read group. The observed
  extra group is the normal project selection closure and did not widen purchase
  authority. The assertion now checks the required purchase capability subset and
  explicitly rejects material, finance, accounting, and configuration groups. The
  corrected sole-selector run passed.
- Approval audit generation now reads the installed role catalog and materialized
  `sc.business.role` versions from the disposable database. G-001 closes only when both
  records bind `group_sc_cap_purchase_manager` and `purchase.approve`; missing materialized
  evidence or unverified runtime evidence leaves G-001 open.
- Removed hard-coded 18-role assertions from the role authority generator and test
  expectations. Generated role bytes, source digests, XML Role source statements, and
  hand-authored wording were regenerated from the canonical XML.

## Installed facts

| Fact | Result |
| --- | ---: |
| Product identities in catalog | 22 |
| Standard enterprise roles | 19 |
| Materialized product-default role versions | 19 |
| New standard role | `purchase_manager` (采购主管) |
| Purchase approval capability source | `group_sc_cap_purchase_manager` |
| Purchase approval business capability | `purchase.approve` |
| Default purchase approval | disabled |
| Suggested purchase step XMLID | retained |
| Purchase approval gaps closed by this batch | G-001 only |
| Remaining open approval gaps | 8 |

The installed role's selectable capability closure contains the three purchase capability
groups plus the shared project-read group. It does not contain material-manager,
finance-manager, accounting-manager, or business-configuration capability groups.

## Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make verify.product.fact_closure.orm`, exactly 1 selector; fresh database `sc_test_61f211463ce1_2e4333414734`; obligations `database_installation` and `installed_facts_to_generated_contract`; role snapshot, assignment, order creation, negative separation, and revocation verified | PASS |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; disposable DB `sc_init_std_a783facde0ea`; expected/observed database identity matched; 22 catalog roles and 19 materialized enterprise roles; cleanup `removed` | PASS |
| Approval audit unit | Executed as the prerequisite of `make verify.init_data.approval_audit.static`; generated evidence reconciliation also passed | 16 PASS |
| Role authority matrix | `make verify.init_data.role_authority_matrix.audit`; 22 product identities, 19 standard roles, purchase_manager mapped only to the purchase approval scope | PASS |
| Role surface exposure | `make verify.frontend.role_surface_exposure_declaration.guard`; 11 unit tests and guard | PASS |
| Product menu contract | `make verify.product.menu.contract_v1.guard`; 8 unit tests and runtime-aligned contract guard | PASS |
| Scene role policy consistency | `make verify.scene.role.policy.consistency.guard` | PASS |
| Workflow action semantics | `make verify.workflow_action_semantics.guard` | 20 PASS |
| Initialization inventory | `make verify.init_data.fact_inventory.static`; source-derived inventory refreshed to 19 roles | 17 PASS |
| Generated evidence | `make ci.generated_evidence.preflight`; all content-bound reports current | 18 PASS |
| Incremental preflight | `make ci.local.iteration`; policy, boundary, and plan reconciliation completed | PASS |
| Agent ledger | `make verify.agent.ledger.unit` | 18 PASS |

The approval-audit unit test ran inside the static audit command and is reported there;
the separate duplicate target was not rerun after the static command. No broad module ORM
baseline, browser matrix, frontend build, persistent migration, deployment, or release
qualification was selected.

## Completion status

| Dimension | Status |
| --- | --- |
| Batch acceptance | Implementation and scoped verification complete; independent review pending |
| Mainline integration | Not started |
| Deployment | Not run |
| User acceptance | Not started |
