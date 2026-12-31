# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `9f86d18c64cdda22acd921f50391022962663f758c8d2108de8e49c708fe2679`
- Initialization source files: `1438`
- Fact rows: `5447`
- XML records/functions: `3952`
- CSV records: `892`
- Hook producers: `8`
- Seed producers: `130`
- Migration producers: `20`
- Model default/init sites: `209`
- Dynamic producers with unknown final count: `432`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 4152 |
| L1 | 514 |
| L2 | 178 |
| L3 | 6 |
| L4 | 26 |
| L5 | 571 |

## Provisional Remediation

| Class | Rows |
| --- | ---: |
| COMPLETE | 55 |
| ISOLATE | 571 |
| KEEP | 3156 |
| MERGE | 1346 |
| NORMALIZE | 155 |
| TEMPLATE | 164 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 582 |
| ascii_only_user_label | 205 |
| duplicate_model_code | 24 |
| duplicate_model_name | 62 |
| missing_user_visible_name | 187 |
| not_registered_in_declared_profile | 11 |
| profiles | 119 |
| redeclared_xmlid | 1337 |
| target_model | 892 |
| technical_base_name | 2 |
| technical_base_xmlid | 6 |

All remediation classes are provisional audit classifications. They are
not an instruction to modify product data; dependency and industry-design
review remains in the later INIT topics.
