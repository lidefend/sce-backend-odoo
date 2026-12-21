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

## Independent review remediation

PR #1314 review identified enterprise-level readiness gaps. The remediation keeps
the same architecture and completes the shared fact chain:

- `R1-01`: business-scope selection opens the existing center selector; saving
  the unchanged default selection persists the enterprise's explicit center
  choices and confirms the scope without a completion marker.
- `R1-02`: enterprise readiness evaluates active enterprise role assignments and
  those assigned users' effective business entry authority. It no longer treats
  the current configuration administrator's menus as enterprise readiness.
- `R1-03`: blocking is opt-in by declared fact policy. Every blocking fact carries
  a reason; projects, material catalog, payment terms and historical project
  member scope no longer block enterprise startup by default.
- `R1-04`: generic runtime feedback is available before and after contract load.
  Manual refresh keeps page identity, while company changes discard stale state.
- `R1-05`: browser consumers use embedded domain status/issues/action identities
  and no longer wait for retired domain reads or maintenance action lists.
- `R1-06`: one catalog call reuses the native handling catalog projection and
  company delivery scope inside that request only.

The same sole product fact closure verifies these behaviors; no additional ORM
selector or full-module regression is introduced.
