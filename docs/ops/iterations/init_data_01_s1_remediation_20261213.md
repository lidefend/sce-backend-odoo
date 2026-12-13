# INIT-DATA-01 S1/S2 Remediation

## Status

- Goal: `INIT-DATA-01-S1-REMEDIATION-20261213`
- Branch: `fix/init-data-fact-audit-integrity-v2-20261213`
- Baseline: `6474dcd00a5d632ea4452592ed53ed39c6383ed4`
- Batch state: active
- Mainline state: separate correction PR required after local reconciliation
- Deployment state: not deployed
- User acceptance state: not claimed

## Boundary

This correction changes only the initialization-data audit tool, its tests,
reports and evidence. Product initialization data remains read-only.

## Evidence

### S1-01 — Odoo ACL CSV

- Odoo `model_id:id` CSV rows are now inventoried as `ir.model.access` facts with
  an explicit resolved `target_model`.
- Repository ACL CSV totals: `smart_construction_core` 826, `smart_core` 78,
  `smart_construction_scene` 8, `sc_norm_engine` 6; total 918.
- Static fact rows increased from 4,373 to 5,291.
- Standard and Demo record facts each contain all 918 ACL records with
  `installed_count=1`.
- Mechanism-generated XMLIDs fell from 15,007 to 14,089 in standard and from
  15,017 to 14,099 in Demo.

### S1-02 — Forbidden-module probe

- Runtime capture queries expected and forbidden modules in both
  `ir.module.module` and `ir.model.data`.
- Standard probes `smart_construction_demo` and
  `smart_construction_acceptance_fixture`; Demo probes
  `smart_construction_acceptance_fixture`.
- Negative tests prove installed forbidden modules or XMLIDs force
  `audit_complete=false` and `reconciliation_clean=false`.
- Fresh standard readback: 2 forbidden modules probed, 0 installed.
- Fresh Demo readback: 1 forbidden module probed, 0 installed.

### S1-03 — Initialization-source identity

- The validity digest now covers 1,405 initialization source files: manifest
  data, XML, CSV, JSON/YAML, Python model/hook/seed/migration logic, modules and
  translations for the declared module closure.
- A mutation test confirms changing a Python Hook value changes the digest.
- Runtime readback reuse binds this complete digest, not only the visible data
  file list.

### S2 — Record results and layer correction

- Standard reconciliation delivers 4,717 record facts; Demo delivers 5,291.
- Tracked reconciliation JSON carries summary/diff identity plus the record CSV
  path and SHA-256; full record rows live in the dedicated CSV to remain below
  the public-history RH007 oversized-blob threshold.
- Cross-module overlays have `installed_count=null` and explicit
  `cross_module_overlay` status rather than being reported as missing.
- `account.payment.term` is classified as L1 reference configuration.

### Fresh isolated reconciliation

| Measure | Standard | Demo |
| --- | ---: | ---: |
| Declared modules installed | 10 / 10 | 11 / 11 |
| Source XMLID facts | 3,718 | 4,129 |
| Installed module-owned XMLIDs | 17,760 | 17,995 |
| Source XMLIDs absent | 7 | 243 |
| Mechanism-generated XMLIDs | 14,089 | 14,099 |
| Record rows with installed status | 4,404 | 4,591 |
| Unexplained XMLIDs | 0 | 0 |
| Model mismatches | 0 | 0 |
| Installed forbidden modules/XMLIDs | 0 / 0 | 0 / 0 |

### Validation

- `verify.init_data.fact_inventory.unit`: 17 tests passed.
- `verify.init_data.fact_inventory.static`: passed; 5,291 facts.
- `verify.init_data.standard.orm`: passed against a fresh disposable database.
- `verify.init_data.demo.orm`: passed against a fresh disposable database; the
  known `demo_full` Seed dependency failure remains a product finding.
- `verify.agent.ledger.unit`: 18 tests plus ledger guard passed.
- `verify.ci.path_ownership.unit`: 33 tests passed.
- `verify.docs.links`: 5 tests passed.
- Both disposable audit databases were removed; no `sc_init_std_*` or
  `sc_demo_init_audit_*` database remains.
- `ci.delivery.freeze.prepare`: passed and refreshed generated evidence.
- PR #1256 `public_guard` initially failed only on RH007 oversized JSON blobs.
  The facts were moved to record-level CSV with JSON SHA binding, then regenerated;
  no audit assertion or pollution check was weakened.
- #1256 remains a closed superseded attempt because its remote ancestry retained
  the initial oversized blobs. The replacement branch starts from one clean
  single-tree commit over current main.

### Correction products

- `docs/audit/init_data_01/init_data_fact_inventory.json`
- `docs/audit/init_data_01/init_data_fact_inventory.csv`
- `docs/audit/init_data_01/runtime_reconciliation_standard.json`
- `docs/audit/init_data_01/runtime_reconciliation_demo.json`
- `docs/audit/init_data_01/installed_facts_standard.csv`
- `docs/audit/init_data_01/installed_facts_demo.csv`
