# Mainline scheduled CI long-chain repair, batch 6 (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `30462ebc5942b6bb462a5def54a321203166bfc7`
- Parent scheduled repair PR: #1099
- Failed exact-main operator full audit:
  - `frontend_release_gate.yml`: `46792688759`
  - failing job: `frontend_release_gate` / `143158837239`

## Responsibility declaration

- Formal Product Layer: P0 + P4
- Layer Target: temporal authority across relation-subview delivery carriers
- Standard vs User-Specific: platform mechanism

## Observed failure

The settlement-order form opens `sc.settlement.order` record 1 through action 862
and stops with:

```text
ContractGapError
field.date_request.temporal
P0:smart_core:temporal_kind_and_timezone_authority_projection
```

The saved 8.6 MiB failure contract shows the source of the inconsistency:

- `relation_entry` / `subview.tree.columns[date_request]` has temporal;
- `subview.tree.columns_schema[date_request]` does not;
- `subview.fields.date_request` does not;
- `relation_entry.search_dialog.columns[date_request]` does not.

The frontend correctly rejects the incomplete contract. The defect is in the P0
relation-subview projection, where only one of several delivered carriers was
enriched.

Evidence:

- frontend release artifact from the failed exact-main run (retained locally;
  the technical artifact identifier is omitted because RH018 classifies its
  digit shape as a phone pattern)
- SHA256 `f187bb69b24eecbca51d2189b2481023710bfc38f010504ee232a8c34099b527`
- retained copy:
  `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-06-20261202/frontend-release-46792688759-artifact.zip`

## Repair

The relation parser will enrich relation field metadata with canonical temporal
authority before producing tree schemas and field maps, and the relation
search-dialog builder will preserve that declaration on its columns. The focused
test will traverse every `date_request` occurrence in the final contract rather
than sampling one tree-column carrier.

The assembled cache advances to `v172` with source digest
`37ef5915c1f37990808f318c424c0d653c3ee1e7c4ede479fe41b665aff2b31f`.
The P0 source-hash baseline for `ui_contract_v2.py` is re-pinned to
`57f92d008dc8325722a92d947a5eeeada8c2d333926daccd1b2a7e03c91c97a5`.

The product repair is model-agnostic: parser metadata and relation search-dialog
columns derive temporal authority from field type for every date/datetime field.
Only the regression assertion names the concrete settlement-order occurrence
that exposed the carrier gap.

## Local verification

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| focused settlement relation-subview ORM method | PASS, 1 test | `.runtime/test-baseline/1796178977744614307/receipt.json` |
| `verify.changed_tests.orm` | PASS, 18 tests | `.runtime/test-baseline/1796179058031419063/receipt.json` |
| `verify.contract.subviews.guard` | PASS | direct terminal run |
| `verify.unified_page_contract.v2.assembler` | PASS at cache `v172` | direct terminal run |
| earlier `ci.local.iteration` after the P0 repair | PASS, 23 executed targets, 533 tests | `.runtime/frontend-dev-validation/executions/20261202T024056Z-2939886-527855205/receipt.json` |
| acceptance profile unit | PASS, 44 tests | direct terminal run |
| `verify.g1.acceptance.baseline` | PASS, 15 tests plus fingerprint guard | direct terminal run |
| `verify.acceptance.runtime.tooling.unit` | PASS, 132 tests | direct terminal run |
| final combined `ci.local.iteration` | PASS, 30 executed targets, 964 tests | `.runtime/frontend-dev-validation/executions/20261202T030817Z-3154480-7728228/receipt.json` |
| local browser release audit | excluded locally per owner direction | exact-head PR CI and exact-main six-workflow audit own browser release qualification |

## Acceptance environment recovery

The retained persistent acceptance database could not load the current registry:
`sc_capability.operations` was absent while the current model declared it. This
was an environment baseline defect, not another product-contract failure. The
governed `acceptance.runtime.baseline_rebuild` entry completed a verified cold
backup before recreating the exact three volumes:

`/home/lidefend/workspace/sce-offrepo/artifacts/frontend-acceptance/recovery/20261202T030042Z-88407ab752d1`

The fresh source install then passed all required modules, XMLIDs and product
base keys. Two registered host ports were found to collide with unrelated
worktree environments: local acceptance `19083` with the clean-tenant
rehearsal, and disposable acceptance `18092` with local platform control. The
P4 profile now assigns exclusive `19084/19094` carrier ports and `18094` for
the disposable backend; focused profile tests pin those identities.

For daily iteration, temporary acceptance data is rebuilt from source rather
than treated as durable business data. Local contract and decoder evidence is
required for this P0 repair. Full browser execution remains the release gate
and is intentionally left to the exact-head PR and exact-main workflows rather
than repeated locally.

## Current state

- Batch: `verification_pending` pending exact-head PR checks.
- Mainline for batch 5: integrated at
  `30462ebc5942b6bb462a5def54a321203166bfc7`.
- Scheduled release: failed by this P0 contract projection defect; no release
  qualification is claimed.
- Deployment/user acceptance: not applicable.

## Batch 7: canonical field-node continuation

Batch 6 merged as main
`88c641031033f2559ae717a2ddcf634831987a73`. The exact-main full audit
then showed the main settlement tree carriers were repaired, but the
standalone `payment.request` form still omitted temporal authority from the
canonical `type: "field"` node for `date_request`; the same value existed only
under `fieldInfo`.

The P0 native field-node projection now also copies the canonical temporal
declaration onto the node itself. Regression coverage includes both a direct
`_native_field_node` unit assertion and the settlement native-lowcode ORM
class. PIT-067 records the distinction between fieldInfo evidence and the
consumed field node.

The assembled-contract cache advances to `v173`. The new local receipt and
exact-head PR browser gate remain required; exact-main release qualification is
still pending.

Local verification for the continuation:

- `_native_field_node` P0 unit: PASS within the 25-test module
- settlement native-lowcode ORM class: PASS, 13 tests
- real polymorphic contract integration/decode: PASS, 2 decoder tests
- final `ci.local.iteration`: PASS, 34 executed targets, 913 tests
- `verify.contract.schema.declaration.sync`: PASS at schema SHA
  `5ca415d45a96...`
- Odoo evidence marker extraction now tolerates logger text appended directly
  after the base64 payload; its P4 unit covers the recovered boundary.

## Batch 8: relation-column consumption and PR lane closure

After batch 7 merged, exact-main still failed. The captured contract proved all
five relation/model responses already carried temporal authority on every
`date_request` carrier. The remaining defect was temporal loss during the
frontend's asynchronous relation-column construction:
`one2manyColumnsFromSubview` read temporal only from the late relation
descriptor, ignoring the current occurrence's declared temporal until that
descriptor arrived.

The column builder now consumes the occurrence/business-column declaration
first and uses descriptor temporal only as the next declared fallback. It does
not derive temporal from field type. The collection-view regression exercises
the pre-descriptor frame.

PR #1102 also exposed a validation-routing gap: its authoritative frontend
release command was skipped because contract consumers were routed to a focused
diagnostic lane. Contract producer/decoder and form/relation consumption paths
now set `frontend_contract_release_required=true`; the release range includes
the complete `app_config_engine/**` production path, native view/tree parser,
contract lifecycle, Contract V2 core/handler/utils/model families, canonical
frontend decoder, and form/relation consumers. PRs run the authoritative
release command for those paths. Focused diagnostics remain supplemental.

PIT-068 and PIT-069 record the PR routing and asynchronous-consumption failures.

Local verification after the final routing expansion:

- collection-view semantics: PASS, 60 tests
- risk classifier/workflow contract: PASS, 88 tests
- component-driver inventory regeneration: PASS, 18 tests
- final `ci.local.iteration`: PASS, all 19 required targets, with 13
  re-executed and 6 valid upstream targets reused; 350 covered test
  observations, of which 160 were newly executed and 190 were reused
- `ci.delivery.freeze.prepare`: PASS

The first final-iteration attempt failed closed with
`baseline_evidence_defect`: the component-driver inventory digest still
described the pre-validation `one2manyUtils.ts` bytes. The governed refresh
entry regenerated the inventory, its 18 tests passed, and the iteration reused
only the six upstream results whose declared inputs were unchanged. No product
assertion, gate, or test was removed or weakened.
