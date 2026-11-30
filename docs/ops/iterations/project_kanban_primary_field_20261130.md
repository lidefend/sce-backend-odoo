# Project Kanban primary field contract repair

## Identity

- Baseline: `f60bda8dfea5538797f15a2fbb3fb0ac7b541285`
- Formal Product Layer: P0 platform kernel product
- Module: `smart_core`

## Observed blocker

On the persistent local development runtime, `demo_full` opened the released
project Kanban and the frontend stopped with `ContractGapError` because
`layoutContract.listProfile.primary_field` was missing.

The live Contract V2 response already declared:

```text
row_primary = name
```

but the final business list-profile projection omitted `primary_field`.

## Root cause

`UiContractV2Handler._merge_business_list_profile()` resolves `row_primary` and
publishes it in the final profile update, but does not publish the
`primary_field` field used by the common frontend title contract.

## Repair

Publish `primary_field` from the same resolved `row_primary` value. No frontend
fallback, model special case or second contract is introduced.

## Verification

- `python3 addons/smart_core/tests/test_ui_contract_v2_boundaries.py`: PASS,
  177 tests.
- `make verify.p0_contract_producer.p0c.unit`: PASS.
- `make verify.unified_page_contract.v2.assembler`: PASS; cache inputs pinned
  to v155.
- `make verify.unified_page_contract.v2.schema`: PASS.
- `make ci.local.iteration`: PASS, 12 affected targets including ORM and
  frontend contract fidelity.
- `make ci.delivery.freeze.prepare`: PASS.

Runtime redeployment and the post-merge project Kanban browser readback remain
pending.
