# P1 enterprise information labels

## Scope

| Field | Value |
| --- | --- |
| Formal Product Layer | P1 construction industry standard |
| Layer Target | native enterprise information view labels |
| Module | `smart_construction_core` |
| Standard vs User-Specific | Construction standard |
| Why Here | Core owns the native enterprise information XML; Odoo applies it through standard module upgrade. |
| Why Not Elsewhere | The frontend must consume backend labels, and the shared partner fact must not be duplicated. |
| Blast Radius | Enterprise information labels and company `vat` metadata only. |

## Required labels

- `企业资料` -> `企业基本信息`
- `税号ID` -> `统一社会信用代码`
- `联邦州` -> `省`

## Source fact

Runtime inspection showed `res.company.vat` is already a related projection of
`partner_id.vat`; company and counterparty values are the same underlying fact.
The inconsistency is a label projection defect, not a missing company field.

## Status

- Baseline: `0a2face17c52f5608811dbfb6cf812d0f7533a56`
- Branch: `fix/p1-enterprise-info-labels-20261129`
- Native enterprise information XML declares `企业基本信息`,
  `统一社会信用代码` and `省`.
- Runtime logic, company model metadata and the shared `partner_id.vat`
  mechanism remain unchanged.
- Owner ruling: presentation-only native XML labels do not require a custom
  verifier; Odoo module upgrade is the application mechanism.
- Exact-head PR integration and standard module upgrade remain pending.
