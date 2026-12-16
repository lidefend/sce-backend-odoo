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

The local frontend release unit replay exposed a stale expectation for the
ordering of form actions. The fixture now checks the declared order for actions
with equal tier and no priority, including the header overflow. The role guard
receipt includes the XML directories traversed through the native menu
manifests, and the navigation receipt includes the bundled policy and the
directly inspected Vue and TypeScript sources.

The same replay found that the collaboration view loaded the reactive form
Store to access three pure selectors. The collaboration view now reads those
selectors from their own module, and the Store continues to export them for its
existing callers. The list action guard also checks the sixteenth ScButton
placement, which is the declared row action slot, by asserting the resolver and
execution both consume the current row.

The professional guard replay exposed four additional failures after the
role check. The entry guard verifies both relays reaching the single contract
fetch and decoder. The form-state guard verifies all three parameter failures
through the same action status event. The list guard passes the current
governance helper signature while checking the same projected capabilities.
The company-scope registry records the existing private batch receipt controls,
including current-record access on readback. These checks do not require a
change to the production contract or batch receipt implementation.
