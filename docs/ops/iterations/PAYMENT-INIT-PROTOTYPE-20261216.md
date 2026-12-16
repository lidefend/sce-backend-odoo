# Payment create initialization prototype

Baseline `9d6dd23da24caacbf6ffddfbbe63e273dc19f6bb`. This is a verification-only branch. Runtime handlers, the release measurement harness and the contract schema are untouched.

## What can be reused

The current create path already has a server-owned form occurrence tree, default record values, native View identity, form/save permissions and source metadata by final runtime sealing. The existing `RequestScopedCarrier` also owns native parsed View and actor-field memoization, binds to request identity and closes in the UI Contract handler. Sharing those facts with initial onchange requires a composition boundary **before** the carrier closes. Sending authority facts back through the browser to use on a subsequent call would change the authority model.

`scripts/verify/payment_create_init_prototype.py` is a disposable Odoo-shell parity seam for a private observed first browser request. It exercises the current contract and onchange handlers. The control reacquires ordinary form authority. The candidate uses the resolved Scene/form fact tuple captured at final sealing, calls current live field/save admission via `_capture_onchange_authorization` and then continues the current native onchange, modifier projection, line patches and warning path. It only reuses authority once, for the same cursor, actor, active and allowed companies, Scene, Action, Menu and native View. It compares against the scope independently recomputed by the reference handler, using recursive type-sensitive equality. Its output contains result paths and counts instead of draft values.

Run this exploratory seam only inside disposable payment acceptance with a real finance actor and a freshly observed first browser payload. Supply the untouched private `api.onchange` params and the corresponding published create Scene params to `compare_payment_initialization(actor, scene_params, first_browser_params)`. The proof operates directly on handlers with an authenticated fixture actor, so production integration must separately enforce credential-principal, intent, business scope and exact request-context checks. Existing product handlers stay in place. Rollback for this branch is removal of the independent verification commit.

## Repeated fact production to verify in PERF-04

| Execution site at the baseline | Default field set and context | Meaning for reuse |
| --- | --- | --- |
| `ui_contract_v2._create_defaults_fingerprint` | Readable model fields excluding `id` and `display_name`, with resolved route context and extra relation identity/display/version normalization | Request-local candidate for sharing the raw defaults with the next broad read when effective context and field inputs are identical. Preserve the fingerprint projection itself. |
| `PageAssembler._inject_create_defaults` | Broad model fields in the assembled page's effective context, except those two display fields | Model input may overlap the fingerprint. Output converts many2one identities to presentation tuples and is separate from the fingerprint's representation. |
| `api.data._op_default_get` | Contract-declared subset, intersected with renderer fields and server-readable fields. Reads `primaryDataSource.params.context` | A broad earlier read does not establish subset equivalence. Odoo overrides can branch on requested names or context. Compare exact field lists, context, type and absent keys. |
| `ApiOnchangeHandler.handle` | Untouched native spec fields when changes survive draft admission, in the onchange effective context | The submitted draft is not authority. Default restoration remains necessary for untouched fields. Count any native initialization calls separately from this explicit supplement. |
| `PageAssembler._build_relation_inline_create_contract` | Required fields on the **target relation model**, omitting name/display and existing defaults | This is a separate admission projection. Treat per-target calls and fields separately. |

## Existing wire contract and gaps

V2 `dataContract.mainData` can hold initial model values and `statusContract` can hold effective control state. The current strict snapshot schema has no declared create initialization result, completion/admission marker or standard carrier for the full onchange response. Existing V2 patch delivery is separate. Native response semantics include line commands, modifiers/domains, warnings, applied fields, and relation identities; folding values into `mainData` alone loses distinctions. The consumer currently resolves an authoritative default read, preserves labels only when identity matches, records present fields, selects live-writable onchange-trigger fields, normalizes x2many values, and applies the first response before baseline snapshot and autosave restoration.

Further proof needs the actual default-field set and full effective context captured with the first browser input. Test an identical actor and authorized form with defaults false/zero/null/absent, relational context/labels and x2many line changes, warnings, readonly/hidden occurrences, permission or context changes, and later edits through ordinary realtime onchange. Only after parity and a same-environment browser benefit can the wire negotiation and frontend lifecycle sequence be finalized. An initialization result that differs with draft or live facts cannot use a 304 based only on old form identity. No cross-request authority caching is proposed.

## Evidence limits

Four Python checks pass for the comparison seam, request rejection, field presence/types, warnings and line order. The seam uses a synthetic handler double locally. Live default production, reducing the number of native default reads, timing and browser parity are pending. The independent prototype demonstrates where to compare one eliminated form-authority rebuild, without claiming full create initialization or the 1,600 ms release target.
