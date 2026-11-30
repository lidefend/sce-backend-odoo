# Enterprise Center Contract Closure 01

## Identity

- Baseline: `32e6887da591763798f6882498a6409d6c83087f`
- Branch: `fix/enterprise-center-contract-closure-20261130`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: `smart_construction_scene` enterprise center activation catalog

## Observed defect

The daily deployment at `32e6887da591763798f6882498a6409d6c83087f`
served `scenario_activation_catalog.v4`, but its `center_activation`
presentation required `clear_label`, which the backend did not declare. The
frontend fail-closed contract gap therefore prevented the `wutao`
initialization browser session from rendering the center selector.

Owner interaction review rejected the implied global-disable wording. The save
action is now consistently named "保存业务中心设置": checked centers are
enabled, unchecked centers are disabled, and every other center keeps its
current state. The frontend no longer requires a special global-disable label.

## Boundary

- Remove the unused global-disable presentation field from the frontend contract.
- Declare the user-centered save label and helper text in the P1 catalog producer.
- Add backend assertions for the save label and per-center explanation.
- Exercise the same contract through the enterprise initialization ORM journey.
- Do not synthesize the label in the frontend.
- Do not change center lifecycle semantics, permissions or business data.

## Verification plan

- Focused backend catalog contract tests.
- Exact-head protected PR checks.
- Daily deployment and authoritative runtime-version readback.
- Real `wutao` browser journey for enable, reload, disable, reload and recovery.

## Results

| Gate | Result | Evidence |
| --- | --- | --- |
| P1 catalog and center contract | PASS, 198 tests | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-CONTRACT-CLOSURE-20261130/backend-unit.log` |
| Frontend scenario lifecycle and consumers | PASS, including 15 center/advanced cases | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-CONTRACT-CLOSURE-20261130/frontend-lifecycle-user-centered.log` |
| Frontend lint | PASS, 0 errors and 8 warnings | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-CONTRACT-CLOSURE-20261130/frontend-lint-user-centered.log` |
| Frontend strict typecheck | PASS | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-CONTRACT-CLOSURE-20261130/frontend-typecheck-user-centered.log` |
| Frontend production build | PASS, fingerprint `f43a03ca4fcb09a19a75d77ddbdfd55d99210c03b34b91592d3cb61dbd419484` | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-CONTRACT-CLOSURE-20261130/frontend-build-user-centered.log` |
| Agent ledger consistency | PASS, 18 tests | command output in the run ledger |
| Navigation publication consumers | PASS, 295 tests | command output in the run ledger |
| Test coverage registry | PASS, 21 tests | command output in the run ledger |
| Local runtime ORM | not_run, environment_defect | `.runtime/frontend-dev-validation/executions/20261130T101535Z-898158-431575554/receipt.json` |
| Exact-head remote integration | required/pending | protected PR CI |
| Daily browser acceptance | required/pending after deployment | `wutao` on the daily tenant entry |

The local runtime lane produced no product assertion and collected zero tests: the
governed test environment failed before the ORM suite started. The exact-head
remote integration lane owns that coverage.

The pre-fix daily response is preserved at
`.runtime/final-acceptance/enterprise-center-lifecycle/daily-browser/catalog-response.json`.
It declares `scenario_activation_catalog.v4` with ten centers and 42 scenarios,
but omits `center_activation.clear_label`; the browser's fail-closed contract
gap is therefore a real deployed product defect rather than a locator failure.
