# Mainline release performance probes

Baseline `4ed02411ca8d52acb9815d4d527372f8ee625b0b`. MAIN-01 attributes project intake readiness. MAIN-02 attributes conditional contract reads and first onchange. Existing release assertions, budgets and product behavior continue to apply.

The first disposable attempt was rejected before provisioning because
`sc-fe-local-release` belongs to another worktree. The existing GitHub
frontend dispatch accepts an opt-in readiness diagnostic on a topic branch.
The input is disabled on main, scheduled validation and ordinary PR checks.
