# Enterprise Center Contract Closure 01

## Identity

- Baseline: `32e6887da591763798f6882498a6409d6c83087f`
- Branch: `fix/enterprise-center-contract-closure-20261130`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: `smart_construction_scene` enterprise center activation catalog

## Observed defect

The daily deployment at `32e6887da591763798f6882498a6409d6c83087f`
served `scenario_activation_catalog.v4`, but its `center_activation`
presentation omitted `clear_label`. The frontend correctly treats that missing
declaration as a contract gap, so the `wutao` enterprise initialization browser
session showed "业务场景目录契约不完整" instead of the center selector.

## Boundary

- Add the missing declaration to the P1 catalog producer.
- Add a backend assertion that the declared frontend field is present.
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
