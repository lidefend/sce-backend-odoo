# Practice payment-method constraint removal

Baseline: `8f6a9e0e5985c71cc5796e87e60d7a59eae6001c`

## Scope

- P1: remove the low-value `payment_method` submission constraint while retaining draft save and payer-account completeness.

## Exclusions

No approval policy, permission, route, frontend inference, payment ledger, capability matrix or unrelated product-fact changes.

## Acceptance

- Draft save and submit both work without a payment method.
- Payer and payee account completeness checks remain authoritative.
- No user-facing snapshot terminology is introduced.
- The sole product fact closure selector proves installed facts against the generated contract.

## Status

User decision: payment method has insufficient business value and is not a submission prerequisite.

The model-level readiness computation, submit-button visibility predicate and
server-side submit rejection have been removed. `payment_method` remains an
optional descriptive field. Draft save and submit both work without it.

## Verification

- `make verify.product.fact_closure.orm`: passed 1 real installed-facts-to-contract test.
- `make verify.unified_page_contract.v2.assembler`: passed 66 non-zero checks.
- `make ci.local.iteration`: passed the affected backend validation set.
