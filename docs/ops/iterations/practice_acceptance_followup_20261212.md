# Practice acceptance follow-up

The baseline is e56e6553668f087c752227423620e68206b395ca. The batch addresses the reported non-performance defects. P0 owns contract action identity, web consumption, and HTTP result semantics. P1 owns the standard payment workflow and scenario diagnosis. P4 owns daily runtime identity propagation.

Required local checks cover installed product facts, assigned approval execution, native view and frontend consumers, low-code configuration, HTTP result status, and deployment identity. Exact-head integration gates remain required. Persistent tenant writes, deployment, production acceptance, and performance are excluded from this source verification run.

Practice findings and evidence are recorded under `.runtime/practice-user-acceptance-e56e6553/` and `.runtime/practice-api-full-audit-e56e6553/`.


## Assigned approval diagnosis

Practice returned three action rules for the same payment approval method and source key. The archived screenshot and audit report do not contain the individual rules' source traces, so they cannot identify the three deployed occurrences. The stock payment request form declares one native approve button. A generic model contract and the action-bound detail Scene can resolve different effective form inputs.

P1 business-action availability uses the existing approval instance and current reviewer verdict. The P0 assembler binds a runtime business action to every matching authored native occurrence and deduplicates only equal native identities. Therefore an action source key can be shared across multiple legitimate occurrences. A synthetic three-occurrence test reproduces this mechanism without depending on multiple approval steps. Practice payment request 4 was approved through the detail route and read back as validated. The My Work failure occurred while preparing the action before any approval write.

The correction projects an independent assigned-work-item action in an authorized work-item contract. Normal form occurrences retain their identities. Execution rechecks the assignment and resolves the same exact action and status from a fresh contract. The correction leaves approval setup and step sequencing under the existing policy and review instance.


## Local verification

- The three-occurrence action projection regression passed. The separately installed ORM cases completed the assigned approval and read back the review, then verified that an execution without a required payment method is blocked in both the generated form and the handler.
- The HTTP relation-dialog regression, strict frontend type checks and development build passed. Scenario diagnosis, HTTP status mapping, configuration coverage reporting and daily runtime version authority passed their focused checks.
- The installed product facts and generated contract reconciliation passed in the core-module test environment. The deployed Practice tenant has no verification against this source candidate.
