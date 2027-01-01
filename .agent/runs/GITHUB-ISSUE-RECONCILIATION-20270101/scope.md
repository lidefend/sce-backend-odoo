# GitHub Issue Evidence Reconciliation

- Formal Product Layer: P4 ops delivery tool.
- Layer Target: GitHub issue evidence reconciliation.
- Module: `ops/github-governance`.
- Standard vs User-Specific: platform-generic delivery governance.
- Why Here: issue closure is a remote governance mutation that must verify the exact live main and the evidence that proves the issue was repaired.
- Why Not Elsewhere: product source must not encode issue state, and direct `gh issue` writes bypass the repository's Make boundary.
- Blast Radius: one explicitly numbered GitHub issue comment and state transition after exact SHA, clean-workspace, remote-main and evidence checks.
- Exclusions: pull requests, product behavior, databases, runtime services, production deployment and official releases.

The new unit target is registered in the existing incremental selection planner so changes to either implementation or its test select `verify.github.issue_reconciliation.unit`; it does not expand product-module validation.

The manual mutation target is registered in the existing zero-reference disposition as `ops_tooling`, and the reviewed frozen count is advanced by exactly one so this intentional operator entry cannot create an unregistered verification surface.

## Verification

- `make verify.github.issue_reconciliation.unit`: PASS, 7 tests.
- Incremental planner registration: PASS; implementation or test changes select `verify.github.issue_reconciliation.unit`, while the manual `github.issue.close_verified` mutation remains out of automatic execution lanes.
- `make ci.local.iteration`: PASS; 15 affected targets exited zero, including agent ledger, path ownership, workflow contract, incremental planner, the new issue reconciliation unit and verification-lane coverage.

No live GitHub issue was commented on, closed or otherwise mutated by the candidate verification.

## Host CLI correction

The first live close attempt stopped before mutation because the installed `gh issue view --json` surface does not expose `isPullRequest`. The operation now reads the REST Issue object and distinguishes pull requests by `pull_request`, matching the host API. A regression assertion proves the target no longer depends on the unsupported CLI JSON field.

The owner ruling is to close issues that have empirical evidence of repair on the latest main and keep unresolved issues open for remediation. The governed entry therefore accepts one issue at a time, requires a clean main worktree equal to the live remote main, requires the full expected SHA and issue reference in the evidence file, records a deterministic marker to prevent duplicate comments, closes only after the evidence comment, and reads the closed state back.
