# Full release verification repair

The operator audit of main `441b68808` identified two P4 verification failures.
The professional check expected a role sequence without the installed purchase
manager. The frontend test harness evaluated the current selection handler
without providing its route policy dependencies.

This candidate carries the verification fixes already prepared on PR #1274.
Product authorization declarations, runtime navigation and performance
budgets are outside the scope.

[Professional quality evidence](https://github.com/lidefend/sce-backend-odoo/actions/runs/49683085428)
[Frontend release evidence](https://github.com/lidefend/sce-backend-odoo/actions/runs/49683098110)

Both failures reproduced on the clean product baseline. With the verification
changes, `make verify.construction.policy_maps.unit` passed 11 tests and both
split guards. `make verify.frontend.navigation_initialization_race.unit`
passed its bundled probe. The audit of `441b68808` also recorded a payment form
open median of 3775 ms against the 1600 ms absolute budget. The performance
step passed its same-environment comparison. This candidate keeps that debt
visible and is scoped to the two audit test failures.

The incremental planner selected unrelated native descriptor conformance and
ORM revalidation work. Execution was stopped before those targets under the
repository's product-verification constraints (PIT-134). The two focused
offline checks are the evidence for this verification-only delta.
