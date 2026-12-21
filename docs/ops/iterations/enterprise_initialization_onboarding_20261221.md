# Enterprise initialization onboarding

- Goal: `ENTERPRISE-INITIALIZATION-ONBOARDING-20261221`
- Baseline: `1f2b6c2ee56142129901e9f9afb47db083b0a83f`
- Branch: `feature/enterprise-initialization-steps-20261221`
- Product layer: P1 enterprise initialization
- Status: active

## Product boundary

Enterprise initialization tells an enterprise administrator whether the company
can start using the system, which issues block that start, and which existing
native entry handles the next action. Daily product configuration remains the
complete configuration surface organized by professional domain.

The backend owns the onboarding order, business-scope position, readiness status,
blocking semantics, plain-language copy and remediation target. The frontend only
renders and opens those declared facts. Existing models, native actions,
permissions and tests remain the shared configuration authority.

## Acceptance

- The catalog evaluates all existing domains in onboarding order without adding a
  second diagnosis domain or step engine.
- Business scope is shown immediately after enterprise identity.
- Missing authorization targets enterprise role assignment.
- Issues distinguish blocking work from optional completion.
- Domain expansion shows current facts, unresolved issues and the next native action.
- The initialization contract does not duplicate the complete daily-maintenance
  action list.
- The Start using system action follows backend readiness.

## Verification

See `.agent/runs/ENTERPRISE-INITIALIZATION-ONBOARDING-20261221/run.json` for the
raw checkout and evidence identities.

- Product fact closure: passed, 1 required ORM case.
- Frontend contract lifecycle and component consumption: passed.
- Strict typecheck, affected-source lint and frontend build: passed.
- Governed initialization consumer unit checks: passed, 25 cases.
- Agent ledger and documentation links: passed.

Assertions bind effective contract relationships and action identities. Product
copy is supplied by the fact layer and may change without changing test
expectations. Local evidence does not claim remote integration or deployment.
