# Agent execution pitfall gate

## Identity

- Baseline: `da905ff1890de2f5f7d4cda93161842800a873c1`
- Branch: `fix/agent-execution-pitfalls-20261130`
- Layer: P4 execution and delivery tooling
- Runtime writes: none

## Problem

Historical failures repeatedly reappeared under different surface symptoms:
contract projection gaps, permission closure, native view semantics, draft
ownership, relationship domains, action execution, cache invalidation,
deployment identity and validation-lane mismatch. The existing run ledger
recorded each occurrence but did not force a new executor to read prior root
causes before changing code.

## Mechanism

`.agent/EXECUTION_PITFALLS.md` is the single historical knowledge source. The
initial baseline contains 60 consolidated recurring-pattern entries derived
from the existing 488 run records and 690 iteration records.

`make agent.pitfalls.read` prints the complete source and writes an ignored
receipt bound to:

- current branch;
- current full commit;
- complete pitfall-source SHA-256;
- entry count and last `PIT-NNN`.

`make agent.run.resume`, `agent.run.begin` and `agent.run.record` fail closed
unless the receipt is valid and its commit remains in current history. A source
change, branch switch or lost receipt history requires a fresh read.

## Automatic incident capture

A failed `agent.run.record` now requires one of:

- `AGENT_PITFALL_ID` referencing an existing pitfall; or
- complete `AGENT_PITFALL_TITLE`, symptom, actual root cause, required rule,
  verification and source evidence.

For a new pitfall, the entrypoint assigns the next `PIT-NNN`, appends the
structured section, validates every source reference, and immediately refreshes
the reading receipt. Pending root-cause placeholders are rejected.

## Validation

- `verify.agent.pitfalls.unit`: PASS, 7 non-zero tests. It exercises read
  gating, stale source, stale receipt commit, append/update receipt behavior,
  unknown references, pending root-cause rejection and failed-check association.
- `verify.agent.resume.unit`: PASS, 77 non-zero tests. It proves the existing
  run-context lifecycle still resolves only after the pitfall receipt is valid.
- `verify.frontend.dev.incremental.unit`: PASS, 312 non-zero tests.
- `verify.ci.path_ownership.unit`: PASS, 29 non-zero tests.
- `make ci.local.iteration`: PASS; all selected governance targets exited zero.
- No database, service, credential, product runtime or deployment write was
  performed.

## Rollback

Revert this branch. No product code, business data, database role, runtime
volume or deployment state is changed. Ignored `.runtime/agent-pitfalls/`
receipts can be removed independently.
