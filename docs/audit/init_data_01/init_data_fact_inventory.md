# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `fc90f8327834969fc9e15fb53388cff8b595df844ebd1327a780ce45922e7dca`
- Initialization source files: `1409`
- Fact rows: `5336`
- XML records/functions: `3833`
- CSV records: `918`
- Hook producers: `8`
- Seed producers: `133`
- Migration producers: `15`
- Model default/init sites: `193`
- Dynamic producers with unknown final count: `411`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 4073 |
| L1 | 498 |
| L2 | 171 |
| L3 | 6 |
| L4 | 23 |
| L5 | 565 |

## Provisional Remediation

| Class | Rows |
| --- | ---: |
| COMPLETE | 53 |
| ISOLATE | 565 |
| KEEP | 3113 |
| MERGE | 1289 |
| NORMALIZE | 155 |
| TEMPLATE | 161 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 569 |
| ascii_only_user_label | 205 |
| duplicate_model_code | 20 |
| duplicate_model_name | 48 |
| missing_user_visible_name | 185 |
| not_registered_in_declared_profile | 35 |
| profiles | 98 |
| redeclared_xmlid | 1290 |
| target_model | 918 |
| technical_base_name | 2 |
| technical_base_xmlid | 6 |

All remediation classes are provisional audit classifications. They are
not an instruction to modify product data; dependency and industry-design
review remains in the later INIT topics.
