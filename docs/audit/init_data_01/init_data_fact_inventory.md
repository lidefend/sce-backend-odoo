# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `7a5eb06acdb65d5929ead0ec221da65232d6cec4c483dddd1bd190b2903f09d4`
- Fact rows: `4373`
- XML records/functions: `3787`
- CSV records: `0`
- Hook producers: `8`
- Seed producers: `135`
- Migration producers: `15`
- Model default/init sites: `192`
- Dynamic producers with unknown final count: `412`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 3155 |
| L1 | 457 |
| L2 | 157 |
| L3 | 6 |
| L4 | 24 |
| L5 | 574 |

## Provisional Remediation

| Class | Rows |
| --- | ---: |
| COMPLETE | 53 |
| ISOLATE | 574 |
| KEEP | 2156 |
| MERGE | 1289 |
| NORMALIZE | 156 |
| TEMPLATE | 145 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 569 |
| ascii_only_user_label | 206 |
| duplicate_model_code | 20 |
| duplicate_model_name | 48 |
| missing_user_visible_name | 185 |
| not_registered_in_declared_profile | 35 |
| placeholder_name | 2 |
| profiles | 100 |
| redeclared_xmlid | 1290 |
| technical_base_xmlid | 6 |

All remediation classes are provisional audit classifications. They are
not an instruction to modify product data; dependency and industry-design
review remains in the later INIT topics.
