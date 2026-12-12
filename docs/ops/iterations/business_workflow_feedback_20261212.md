# Business workflow feedback

P1 owns standard payment and supplier declarations and work items. P0 owns native navigation identity, form entry and shared value presentation. The changes apply to the standard construction product. Project leads can create and submit payment requests within the projects they manage.

Local validation uses the affected targets and the product fact closure selector. PR integration and scheduled mainline release use their own candidate identities.

## Reported behavior and fixes

- My Work approval resolves the payment action from the published source key and submits the resulting exact occurrence with the assigned-review origin.
- Payment registration continuations carry the destination menu XML identity. The web route preserves the returned new-form profile and defaults.
- Supplier profile maintenance relies on native company property defaults. An absent company-dependent many-to-one is left to the owning create transaction. Explicitly optional native occurrences of these fields do not acquire a form-level required rule from model metadata. Supplier maintainers can save the profile before the company has an account configured. Authorized accounting maintainers have the installed chart-of-accounts dialog. The platform projects its Scene from the current principal’s published route authority for the exact native action and menu pair. Routed creation also requires the target’s native action and form to allow creation. An unavailable create Scene suppresses only the routed creation capability, preserving an authorized record opener and the parent form. The web client consumes the published Scene key and create mode. Final delivery validation rejects a routed creation capability that is missing its Scene, action or required menu.
- Authorized users can enter edit mode from a read-only draft. The edit request is resolved again against effective form and record authority.
- Contract selectors use the contract display name. Unset non-boolean fields use the shared empty presentation.
- The role home retains pending work cards without a published record scene and sends the user to My Work for processing.
- Project leads may create, maintain and submit payment applications for projects they manage in an allowed company. Processing payment registrations and approving requests use their existing authorities.

The baseline usage evidence is under `.runtime/practice-user-acceptance-37c7f2d0/`. Runtime validation uses the existing isolated test profile. Deployment and tenant writes are out of scope.

## Local verification

- `make ci.local.iteration` passed on the working candidate based on `37c7f2d0172078b33789a273a806eae68951ac08`. The isolated product fact selector ran one test and matched both the installed facts and the generated contracts. It proved the authorized supplier cascade opens its create-form Scene, the supplier profile saves both with and without a configured company payable account, and the project lead receives create and edit authority in the managed project.
- The terminal assembly gate, relation gate, action execution checks, frontend route and form checks, shared field presentation checks and strict frontend type check passed.
- Raw results are in `.runtime/business-workflow-iteration-outbound-gate.log`, `.runtime/test-baseline/1797052866697730139/odoo.log`, and `.runtime/business-workflow-delivery-validation-pinned.log`. The run status, this tracking record, and commit-hook generated reports were updated afterward. The verified runtime code and test selector are unchanged.
- The isolated core-only PR lane asserts that the supplier form remains creatable while an unpublished accounting Scene suppresses routed creation. The complete-product lane asserts that its published Scene resolves to a creatable account form for the accounting maintainer. Both branches record the observed admission outcome.
- Protected PR integration, deployment, and Practice tenant acceptance are pending.
