# Baseline upgrade allowlist

The stable database baseline is a reusable starting point, not a freeze on
product facts. An iteration may legitimately change every module and fact in
its own scope.

Upgrade protection therefore derives an allowed module set for each attempt
from the modules whose sources changed, the configured template module, and
the reverse dependency closure of the baseline module graph. Changes inside
that set are allowed and remain subject to the current contract and product
fact closure. Only unexpected module-state, version, dependency, or
module-owned metadata changes outside that set fail closed.

The receipt records the allowed set, the modules that changed, and the guard
verdict without freezing old product data.

Database template identity is restricted to inputs that can contribute to the
installed database: module source, runtime configuration, and product/contract
documents read by modules. Local runner scripts, governance records, frontend
source, and operation documents remain in the test evidence fingerprint but do
not invalidate a shared database template.

## Verification

`make verify.changed.odoo.tests.unit` passed 109 tests. The focused cases prove
that a core-module change expands the allowlist through the baseline reverse
dependency graph, changes inside that closure are allowed, and unexpected
module inventory, version, dependency, field-ownership, or XML-identity changes
outside the closure fail closed.

An isolated runtime upgrade on the candidate reported `reuse:upgrade`, upgraded
only `smart_construction_core`, passed the database baseline guard, and passed
the unique ORM selector 1/1. The upgrade took 42.0 seconds; the preceding
one-time identity migration rebuild took 254.9 seconds.
