# V1 Entry points and Real Call Graph

## 1. Local

```text
make ci.local.iteration
  -> scripts/ops/agent_run_context.py
  -> scripts/verify/frontend_dev_incremental.py --execute-worktree
       -> run.json scope + exact/dirty delta
       -> select_iteration_targets(paths)
            -> path ownership registry
            -> local RULES
            -> contract mechanism/configuration/generation scope
            -> changed-test owners
       -> RUN selected Make targets
       -> per-target log + receipt
```

The frontend incremental runner is therefore both a selector and executor. It
is not only a frontend runner: it owns the cross-layer local iteration plan.

## 2. Remote risk selection

```text
GitHub workflow
  -> scripts/ci/ci_risk_classifier.py
       -> config/ci/risk_tiering_v1.json
       -> changed paths
  -> public/auth/frontend/professional/merge modes
```

This is a second path decision point. It decides workflow modes, not concrete
backend modules or frontend targets.

## 3. Remote backend

```text
professional_quality_gate.yml
  -> scripts/ci/backend_impact_plan.py
       -> path ownership
       -> module dependency graph
       -> Python import/test-file reads
       -> backend module seeds and affected closure
  -> backend_test_suite.yml / backend_suite_plan.py
       -> focused selectors or owning-module baselines
       -> shards and execution tasks
       -> receipt discovery/reuse decision
       -> execution plan digest
  -> backend_test_receipt.py
  -> verify_execution_coverage
```

`backend_suite_plan.py` imports `backend_impact_plan.py`, but it also owns
focused-selector derivation, sharding and historical receipt reuse.

## 4. Remote frontend

```text
frontend_release_gate.yml
  -> ci_risk_classifier.py
  -> standard/full/skip effective lane
  -> standard frontend unit suite OR full release audit
  -> release/performance evidence
```

Local `frontend_dev_incremental.py` and remote frontend risk classification both
consume path ownership, but select targets through different code paths.

## 5. Acceptance and evidence

```text
validation_delivery_plan.py
  -> agent_run_context.py
  -> acceptance evolution manifest
  -> readiness diagnostics only

agent_run_context.py
  -> run/check input hashes, source head, environment, original log hash

backend_test_receipt.py
  -> exact module/test selectors, execution context and fact/contract readback

local_quick_receipt
  -> exact frozen tree, target coverage and scan coverage
```

`validation_delivery_plan.py` is not an executor or pass receipt. It aggregates
evidence readiness.

## 6. Observed architecture mismatch

The current system has one registries layer, several impact interpreters and
several executors:

| Responsibility | Current owners |
| --- | --- |
| path ownership | `config/ci/path_ownership_v1.json` |
| risk lane | `risk_tiering_v1.json` + `ci_risk_classifier.py` |
| local targets | `frontend_dev_incremental.py` rules |
| backend targets | `backend_impact_plan.py` |
| backend shards/selectors | `backend_suite_plan.py` |
| test coverage catalog | `test_coverage_registry.yaml` |
| guard lifecycle catalog | `registry.yaml` |
| execution evidence | run, backend, Quick and frontend release receipts |
| semantic shadow plan | `change_impact_planner.py` |

The missing object is a shared plan identity and obligation closure consumed by
all of these adapters.
