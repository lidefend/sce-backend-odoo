# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `a6ac036cfdfb44db6d9ad0d0487c793890137ab3e849cf5cf6230a470ec927f9`
- Initialization source files: `1409`
- Fact rows: `5273`
- XML records/functions: `3824`
- CSV records: `864`
- Hook producers: `8`
- Seed producers: `133`
- Migration producers: `15`
- Model default/init sites: `193`
- Dynamic producers with unknown final count: `408`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 4013 |
| L1 | 498 |
| L2 | 168 |
| L3 | 6 |
| L4 | 23 |
| L5 | 565 |

## Provisional Remediation

| Class | Rows |
| --- | ---: |
| COMPLETE | 53 |
| ISOLATE | 565 |
| KEEP | 3043 |
| MERGE | 1299 |
| NORMALIZE | 155 |
| TEMPLATE | 158 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 570 |
| ascii_only_user_label | 205 |
| duplicate_model_code | 20 |
| duplicate_model_name | 48 |
| missing_user_visible_name | 185 |
| not_registered_in_declared_profile | 35 |
| profiles | 98 |
| redeclared_xmlid | 1300 |
| target_model | 864 |
| technical_base_name | 2 |
| technical_base_xmlid | 6 |

All remediation classes are provisional audit classifications. They are
not an instruction to modify product data; dependency and industry-design
review remains in the later INIT topics.
