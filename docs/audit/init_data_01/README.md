# INIT-DATA-01 Auditing Pack

This directory contains the read-only initialization-data fact audit started on
2026-12-13.

The machine inventory and installed-fact files were regenerated after
INIT-DATA-02. The INIT-DATA-01 report's remediation findings remain the historical
pre-remediation baseline; current installed facts are in the CSV and runtime
reconciliation files below.

- [Fact audit report](INIT_DATA_01_FACT_AUDIT_REPORT.md)
- [Static inventory JSON](init_data_fact_inventory.json)
- [Record-level CSV](init_data_fact_inventory.csv)
- [Standard installation reconciliation](runtime_reconciliation_standard.json)
- [Demo installation reconciliation](runtime_reconciliation_demo.json)
- [Standard record-level installed facts](installed_facts_standard.csv)
- [Demo record-level installed facts](installed_facts_demo.csv)

The inventory is evidence for later INIT-02 through INIT-12 design and cleanup.
It is not a cleanup result, a new CI gate or a product-delivery claim.
