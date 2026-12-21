# Mainline Release Qualification Gate Compatibility

## Scope

- Layer: P4 release verification.
- Baseline main: `07c6cfa588a0133f09a8adf1bca2c6cc2e9ea4ff`.
- Affected paths: the isolated runner cleanup script and the CI workflow contract
  test that simulates non-mainline runs.

## Observed failures

1. `test_frontend_lane_keeps_sync_standard_and_candidate_full` inherited
   `MAINLINE_RELEASE=true` from the outer exact-main workflow and therefore failed
   to simulate a pull-request lane deterministically.
2. `self_hosted_runner_cleanup.sh` rejected the valid `mainline_release` frontend
   mode during post-run cleanup after the mainline frontend build.
3. The full public scan still checked the retired user-import location in
   `test_scenario_direct_entry_initialization.py`. The current user-management
   fixture uses the non-personal `synthetic-phone` placeholder in
   `test_runtime_user_management.py`.
4. After correcting that check, the same full scan identified two exact
   historical blobs in `scene_publication_closeout_20261217.md`. They contain
   public GitHub Actions run/artifact identifiers, not personal data; both are
   registered by exact path, blob and rule.

## Boundary

No product behavior, workflow gate, required check or deployment state is changed.
The personal-data protection remains active and now checks the current fixture.

## Local verification

- `MAINLINE_RELEASE=true python3 scripts/ci/test_ci_risk_workflow_contract.py`:
  47 tests passed.
- `python3 -m unittest scripts.ci.test_self_hosted_runner_cleanup`:
  3 tests passed.
- `make ci.local.iteration`: 21 mapped targets passed; receipt
  `.runtime/frontend-dev-validation/executions/20261219T171019Z-333011-603746360/receipt.json`.
- `make security.personal_data_scan`: passed with confirmed matches 0 and exact
  reviewed false-positive suppression.
