# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `c6f787d3e62b22941f94d681fc4bb7a82962512a7d83265def440e6f4bb6badb`
- Initialization source files: `1440`
- Fact rows: `5454`
- XML records/functions: `3955`
- CSV records: `892`
- Hook producers: `8`
- Seed producers: `130`
- Migration producers: `21`
- Model default/init sites: `212`
- Dynamic producers with unknown final count: `436`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 4155 |
| L1 | 517 |
| L2 | 179 |
| L3 | 6 |
| L4 | 26 |
| L5 | 571 |

## Provisional Remediation

| Class | Rows |
| --- | ---: |
| COMPLETE | 55 |
| ISOLATE | 571 |
| KEEP | 3160 |
| MERGE | 1348 |
| NORMALIZE | 155 |
| TEMPLATE | 165 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 583 |
| ascii_only_user_label | 205 |
| duplicate_model_code | 24 |
| duplicate_model_name | 64 |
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
