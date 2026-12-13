# INIT-DATA-01 Initialization-Data Fact Audit

## Status

- Goal: `INIT-DATA-01-FACT-AUDIT-20261213`
- Branch: `audit/init-data-fact-audit-20261213`
- Baseline: `b2fb32626db529860b67bae753c35b94f3ee51ee`
- Batch state: active
- Mainline state: not integrated
- Deployment state: not deployed
- User acceptance state: not claimed

## Boundary

This batch inventories initialization-data producers and installed facts. It does
not modify product XML, CSV, hooks, models, seed profiles, demo carriers, Contract
V2, permissions, Practice data or any persistent business database.

The output distinguishes L0-L6 data layers and provisional remediation classes.
Industry classification and management-template decisions remain in later INIT
topics.

## Evidence

### Static inventory

- `make verify.init_data.fact_inventory.unit`: 12/12 tests passed.
- `make verify.init_data.fact_inventory.static`: 4,373 fact rows generated.
- Source head: `b2fb32626db529860b67bae753c35b94f3ee51ee`.
- Source digest: `7a5eb06acdb65d5929ead0ec221da65232d6cec4c483dddd1bd190b2903f09d4`.

### Standard installation

- Existing `local.clean` disposable carrier only.
- Exactly 10/10 declared standard modules installed.
- 2,800 source XMLID facts in scope; 2,760 module-owned XMLIDs; 40 cross-module
  overlay declarations.
- 17,760 installed module-owned XMLIDs; 15,007 Odoo mechanism-generated metadata
  XMLIDs; 0 unexplained XMLIDs; 0 model identity mismatches.
- 7 source-declared approval-step XMLIDs absent after installation.
- 0 Demo or Acceptance modules/XMLIDs installed.
- Disposable database removed after readback.
- Primary log: `.runtime/init-data-audit/standard-target.log`.

### Demo installation

- Exactly 11/11 declared demo modules installed.
- 3,211 source XMLID facts in scope; 3,171 module-owned XMLIDs; 40 cross-module
  overlay declarations.
- 17,995 installed module-owned XMLIDs; 15,017 Odoo mechanism-generated metadata
  XMLIDs; 50 explained dynamic XMLIDs; 0 unexplained XMLIDs; 0 model identity
  mismatches.
- 236 Demo scenario XMLIDs and 7 approval-step XMLIDs absent after the failed
  `demo_full` Seed.
- `profile:demo_full` failed at `demo_company_membership` because `demo_audit` was
  absent. The comparison to the registry shows that `demo_users`, which creates
  `demo_audit`, is not part of the profile.
- 0 Acceptance modules/XMLIDs installed.
- Disposable database removed after readback.
- Primary log: `.runtime/init-data-audit/demo-target.log`.
- Seed failure log: `.runtime/init-data-audit/demo/demo-seed.log`.

### Audit products

- `docs/audit/init_data_01/INIT_DATA_01_FACT_AUDIT_REPORT.md`
- `docs/audit/init_data_01/init_data_fact_inventory.json`
- `docs/audit/init_data_01/init_data_fact_inventory.csv`
- `docs/audit/init_data_01/runtime_reconciliation_standard.json`
- `docs/audit/init_data_01/runtime_reconciliation_demo.json`

## Findings Entering Later Topics

- `smart_construction_seed` manifest XML installs five dictionary records even
  when `SC_SEED_ENABLED=0`.
- Project operating model, project type and placeholder category are mixed.
- `60 Days` remains an English-only payment-term label and note.
- Six supplier types are installed and coherent enough to retain for INIT-07.
- The 15 approval policies map to 35 installed steps, including 27 XMLID-less
  steps and 7 absent source step XMLIDs.
- The source declares 53 sequences; standard installation contains 65, including
  6 without XMLIDs.
- The official Demo profile has a real dependency defect and stops mid-run.

## Final Local Validation

- `verify.init_data.fact_inventory.unit`: 12 tests passed.
- `verify.agent.ledger.unit`: 18 tests plus ledger guard passed.
- `verify.ci.path_ownership.unit`: 33 tests passed.
- `verify.verification.lane_coverage`: 77 tests plus coverage guard passed.
- `verify.ci.workflow.contract`: 118 workflow-contract tests plus its unit chain passed.
- `verify.frontend.dev.incremental.unit`: 386 tests passed while the temporary
  planner-expectation edit existed; that edit was reverted and is not part of the
  final candidate.
- `verify.r10.performance_ab.profile`: unit profile checks passed.
- `verify.docs.links`: 5 tests passed.
- `ci.delivery.freeze.prepare`: passed and refreshed generated evidence.
- `git diff --check` and JSON/Python syntax checks passed.

`ci.local.iteration` also expanded the Makefile control-plane change into a
shared-contract/P0 ORM selection. That unrelated target
`verify.p0_contract_producer.p0a.descriptor_conformance` failed on an existing
scene authorization assertion (`SCENE_NATIVE_TARGET_NOT_AUTHORIZED`). The target
has no trigger path from this audit's source files and no initialization data was
modified by this batch. The relevant audit, ledger, path, workflow, R10, coverage
and docs targets were executed separately and passed.

## Completion Boundary

The strongest status this batch can establish is facts-audit completion. It cannot
establish that initialization data has been cleaned, that industry standards have
been designed, that the showcase enterprise exists, that a release is deployable
or that user acceptance is complete.
