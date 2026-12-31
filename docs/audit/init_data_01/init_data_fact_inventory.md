# INIT-DATA-01 Static Initialization-Data Inventory

Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)

- Source digest: `32d41eedea7a36522fd70c24f928e5cdac22d03c84ed807984a732ef1185211a`
- Initialization source files: `1437`
- Fact rows: `5446`
- XML records/functions: `3952`
- CSV records: `892`
- Hook producers: `8`
- Seed producers: `130`
- Migration producers: `19`
- Model default/init sites: `209`
- Dynamic producers with unknown final count: `431`

## Layers

| Layer | Rows |
| --- | ---: |
| L0 | 4152 |
| L1 | 513 |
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
| MERGE | 1345 |
| NORMALIZE | 155 |
| TEMPLATE | 164 |

## Detected Review Signals

| Signal | Rows |
| --- | ---: |
| action_target | 582 |
| ascii_only_user_label | 205 |
| duplicate_model_code | 24 |
| duplicate_model_name | 61 |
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
