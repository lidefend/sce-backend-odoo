# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `f2a393ede1b2403b80865e8d7e4360979cfc6295ac48d4a24caa7addf7f1fa09`
- Initialization source files: `1406`
- Fact rows: `5306`
- XML records/functions: `3801`
- CSV records: `918`
- Hook producers: `8`
- Seed producers: `135`
- Migration producers: `16`
- Model default/init sites: `192`
- Dynamic producers with unknown final count: `413`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 4073 |
| L1 | 459 |
| L2 | 171 |
| L3 | 6 |
| L4 | 23 |
| L5 | 574 |

## Provisional Remediation

| Class | Rows |
| --- | ---: |
| COMPLETE | 53 |
| ISOLATE | 574 |
| KEEP | 3073 |
| MERGE | 1290 |
| NORMALIZE | 155 |
| TEMPLATE | 161 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 569 |
| ascii_only_user_label | 205 |
| duplicate_model_code | 20 |
| duplicate_model_name | 49 |
| missing_user_visible_name | 185 |
| not_registered_in_declared_profile | 35 |
| profiles | 100 |
| redeclared_xmlid | 1290 |
| target_model | 918 |
| technical_base_name | 2 |
| technical_base_xmlid | 6 |

All remediation classes are provisional audit classifications. They are
not an instruction to modify product data; dependency and industry-design
review remains in the later INIT topics.
