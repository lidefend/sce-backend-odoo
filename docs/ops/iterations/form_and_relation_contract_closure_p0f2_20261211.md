# P0-F2 Onchange line identity

Base `87196bb33669b241c99567b489763a5e2cb0050c`. P0 owns the explicit line-patch wire. Work covers validation in the API, parity in the V2 patch and contract schema.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Current identity, nonzero API, schema and assembly checks, `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact PR HEAD and current main base | Required |
| scheduled_release | Qualification of current main after merge | Excluded for PR |
| Browser, persistent writes and deployment | Separate from backend PR integration | Excluded |

Product ORM selector `TestScenarioDirectInitialization.test_installed_database_facts_match_contract` with `database_installation` and `installed_facts_to_generated_contract` obligations.

## Identity contract

An explicit line patch names an x2many field of the authorized native view. Its identity is either a producer-supplied nonempty opaque virtual key with ID zero, or a positive persisted record ID with an empty virtual key. A virtual row has an explicit state. Create requires a virtual key. Patch identity is scoped to the current parent draft and relation field. Two distinct fields may use the same local key.

The handler rejects a malformed, mixed or duplicate identity before publishing the response and its V2 projection. It preserves supplied virtual keys across normalization and replay. If the producer provides no stable identity, the operation returns `ONCHANGE_RESPONSE_INVALID`. The normal native x2many command protocol continues through its existing path.

The initial normalizer signature change triggered the existing source-wiring guards. Field authorization now occurs at the native response boundary, before identity normalization. The current guards exercise their existing integration points. PIT-017 applies.
