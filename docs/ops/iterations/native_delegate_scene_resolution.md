# Native-Delegate Scene Resolution

## Symptom

After the daily deployment at `44169c48`, `demo_role_pm` received 76 released
navigation leaves including project ledger and project initiation. Opening either
entry produced:

```text
409 SCENE_NATIVE_TARGET_INVALID: scene declaration or target is missing
```

## Root cause

`system.init` generated native-delegate shells for the synthetic
`entry.<menu_xmlid>` keys. The frontend correctly sends only `scene_key` to
`ui.contract.v2`.

`ui.contract.v2` searched only designed Scene declarations. It did not resolve a
native-delegate key through the same current-user native menu facts used to build
the navigation shell.

## Batch boundary

- P0 Contract V2 Scene admission only.
- Focused real ORM test and this record.
- No frontend, native menu/Action, ACL, release policy, persistence or deployment
  change.

## Validation

- `make verify.ui_contract.v2.revalidation.orm`: passed, 4 tests.
- The positive test sends only `scene_key` and resolves one published
  native-delegate target.
- The negative test provides two authorized pairs for the same Scene key and
  requires fail-closed rejection.
- `make ci.local.iteration`: passed, ten affected targets.
- Contract assembler guard: passed after re-pinning the cache input and bumping
  the cache version.

## Limits

The deployed daily server still serves `44169c48`; this fix is not user-accepted
until its exact merged revision is deployed and the project ledger/initiation
browser journey passes.

## Nested transport follow-up

The deployed browser still returned `unsupported v2 source_type: scene_contract`
after the first fix because the HTTP wrapper keys `intent` and `params` remained
on the normalized native request. `params_from_payload()` then merged the stale
nested `source_type` over `ui.contract`.

The fix removes wrapper-only keys before native contract re-entry. The ORM
regression now uses the real nested `{intent, params}` shape.

Validation: `make verify.ui_contract.v2.revalidation.orm` passed with 4 tests;
`make ci.local.iteration` passed with ten affected targets.
