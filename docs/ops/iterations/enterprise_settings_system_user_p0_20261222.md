# Enterprise settings and system-user P0 remediation

- Goal: `ENTERPRISE-SETTINGS-SYSTEM-USER-P0-20261222`
- Current baseline: `7b92bb64282547bd9d61e24fb0e80f47ec9ec310`
- Original iteration baseline: `839a0b6ac187aa294635869cdaaec2b42db31289`
- Branch: `fix/enterprise-settings-p0-baseline-20261222`
- Product layer: P1 construction-industry product
- Status: verification_pending

## Frozen objective

A provisioned tenant is immediately usable. Enterprise settings has two
permanently available entries: Enterprise Information and System Users.
Professional configuration and the existing 12-domain diagnosis stay outside
the user startup path.

## Ordered implementation

1. P0-01 default business scope directly effective.
2. P0-02 enterprise settings removes the initialization diagnostic path.
3. P0-03 enterprise settings scene exposes only enterprise information and system users.
4. P0-04 system-user creation and enterprise-role authorization share one outcome contract.
5. P0-05 stable role-code import shares the same authorization path.
6. P0-06 contract and sole product fact closure.
7. P0-07 governed Practice acceptance after deployment.

## Validation responsibility

| Layer | State | Entry | Reason |
| --- | --- | --- | --- |
| L0 identity | required | repository, branch and dirty scope | every implementation |
| L1 static and pure tests | required | native declaration and affected unit checks | backend/view/frontend declarations changed |
| L2 product fact closure | required | `make verify.product.fact_closure.orm` | sole required ORM conclusion |
| L2 native mechanism families | excluded | none | owner ruling forbids native ACL/role/module-baseline regression |
| L3 persistent runtime | excluded | none | no persistent database migration |
| L4 frozen candidate browser | excluded | affected generic consumer checks only | no new renderer; Practice acceptance is L4 after deployment |
| L5 remote integration | required | exact-head required PR CI | integration qualification |
| L5 scheduled release | excluded | none | this batch does not qualify a release |

## Results

Enterprise Settings now opens its native scene on the current company record. Its two entries open the company profile and System Users. Business scope management has its own route. System Users creates or imports accounts through the existing enterprise role assignment and approval workflow.

The worktree passed `make verify.product.fact_closure.orm` with one selected case. The receipt confirmed `database_installation` and `installed_facts_to_generated_contract` against 49 scenarios, 144 scenario entries, 25 direct menus, 24 role facts and 11 centers. The registered synthetic tenant verified default scope, explicit overrides, role assignment, approval rejection, duplicate-account rollback, imports and the 50-person authorization batch limit. A project manager with a synthetic contact email submitted project initiation to `approved` without creating an employee record. The test runner confirmed the disposable attempt database was absent after cleanup.

- The latest product fact receipt and raw log are under `.runtime/test-baseline/1797935369982954820/`. The selected scope digest is `a3bd85e6656517c30f9cd6d78dee650b7ce39270f8a96efb08c9601b3111ebc2`.
- Frontend scenario lifecycle, strict type checking, the 28 enterprise configuration consumer unit tests, the 51 button authority unit tests, role-surface checks, and the Contract V2 assembler and stable projection guards passed. Logs are under `.runtime/agent-runs/ENTERPRISE-SETTINGS-SYSTEM-USER-P0-20261222/`.
- The original iteration stopped on the retired workflow statusbar assertion. The fix was committed separately at `de858b8d2fb056e77dfcb9485a6358707e758540` and opened as PR #1328. The enterprise worktree uses the identical test correction and passed all 36 targets in `make ci.local.iteration`. The iteration receipt is `.runtime/frontend-dev-validation/executions/20261222T102745Z-2879767-72668523/receipt.json`.
- All four required GitHub checks passed for PR #1328 at `de858b8d2fb056e77dfcb9485a6358707e758540`. The owner confirmed review and authorized squash merge. PR #1328 merged into main at `7b92bb64282547bd9d61e24fb0e80f47ec9ec310`.
- `make ci.delivery.freeze.prepare` passed with current generated evidence. The enterprise branch was synchronized to the verified main revision through the governed unpublished-branch entrypoint.
- Exact-head PR CI, deployment and Practice acceptance remain pending. The local result applies to the working tree based on the recorded baseline. Rollback is the source and declaration diff. The only database writes for this verification used disposable test carriers.

## PR #1329 R1 remediation

The original pull request stays open for renewed review. The R1 import uses the shipped CSV and native import handler. An active new account requires a valid email address. The successful transaction queues the native set-password email with a 24-hour link. The recipient sets a password through that link and then signs in with the imported login. An inactive account is imported without sending an invitation. An administrator can enable it and arrange a password reset through the existing account process. Preview rolls back the account, invitations and role requests. The outcome messages list the predicted or recorded role status, and the import phase indicates whether the operation was a preview or a save.

Role-code import accepts only current-company, enabled, published product-default roles that pass the existing enterprise assignment checks. Each approval retains its full original snapshot. The executor can reconstruct that baseline through exact, completed grants from the same submission and must reproduce the original plan in full before applying the next approved grant. It then checks the resulting sources and model permissions against the current execution plan. Pending assignments with existing reviews do not enter a second batch when the import is retried with a different row grouping.

The administrator opens Business Center Maintenance from Product Configuration. The published composition governs runtime navigation and D-12 diagnosis. The maintained composition supplies installation evidence.

The professional workflow rebuilds both owned-logic plans from the authorized base and head and verifies both plan digests and the closure requirement before passing scopes to the existing ORM entry. Product acceptance continues to use the existing single selector. Practice requires the separately authorized deployed verification.

The R1 worktree passed the single installed-database case with cleanup marked absent. The receipt is `.runtime/test-baseline/1797938791195199423/receipt.json`. The check exercised the shipped CSV through the actual import handler, preview rollback, invitation queueing, replay, invalid role sources, current-company enforcement, mixed outcomes and both approval orders. Targeted navigation lifecycle, configuration consumer and CI precise-selection checks passed. The browser consumer enters from the navigation and reads the switch state after changing and restoring it. That journey still requires the governed browser environment.

## PR #1329 R2-01

Managed system-user imports accept `sc_business_role_codes` as the role input. The model rejects mapped role-selection and permission-group fields before the native loader runs, including relational field paths. The existing single-user form continues to use its role selector. The review and deployment stages remain pending. During governed deployment, verify that the industry module upgrade installs `submission_key` and `execution_snapshot` before Practice acceptance.
